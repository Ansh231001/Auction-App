"""Utility to port an existing local SQLite auction database into PostgreSQL."""

import argparse
import asyncio
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List
from sqlalchemy import Boolean, DateTime, Enum as SAEnum, JSON, Table, Uuid, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import Base, get_engine, get_session_factory
import app.models  # noqa: F401
from app.models import (
    Auction,
    AuctionCategory,
    AuctionEvent,
    AuctionPlayer,
    AuditLog,
    Bid,
    IdempotencyRecord,
    Player,
    PlayerAllocation,
    PlayerCategory,
    Team,
    TeamMember,
    User,
)

MIGRATION_TABLES: List[type[Base]] = [
    User,
    Auction,
    Team,
    TeamMember,
    PlayerCategory,
    Player,
    AuctionCategory,
    AuctionPlayer,
    Bid,
    PlayerAllocation,
    AuctionEvent,
    AuditLog,
    IdempotencyRecord,
]


def _convert_value(col_type: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(col_type, Boolean):
        return bool(value)
    if isinstance(col_type, DateTime):
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        return value
    if isinstance(col_type, JSON):
        if isinstance(value, str):
            return json.loads(value)
        return value
    if isinstance(col_type, SAEnum) and col_type.enum_class is not None:
        return col_type.enum_class(value)
    if isinstance(col_type, Uuid):
        return str(uuid.UUID(str(value)))
    return value


async def migrate_sqlite_to_target(
    sqlite_path: Path,
    db: AsyncSession,
    replace: bool = False,
) -> dict[str, int]:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")

    conn = sqlite3.connect(str(sqlite_path))
    conn.row_factory = sqlite3.Row

    try:
        sqlite_tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if replace:
            if db.get_bind().dialect.name == "postgresql":
                table_names = ", ".join(m.__tablename__ for m in reversed(MIGRATION_TABLES))
                await db.execute(text(f"TRUNCATE TABLE {table_names} CASCADE"))
            else:
                for model in reversed(MIGRATION_TABLES):
                    await db.execute(model.__table__.delete())
        else:
            existing = (await db.execute(select(User.id).limit(1))).scalar_one_or_none()
            if existing is not None:
                raise RuntimeError(
                    "Target database already contains data. Re-run with --replace to overwrite it."
                )

        counts: dict[str, int] = {}
        deferred_auction_links: list[dict[str, Any]] = []

        for model in MIGRATION_TABLES:
            table: Table = model.__table__
            tname = model.__tablename__
            if tname not in sqlite_tables:
                counts[tname] = 0
                continue

            rows = conn.execute(f'SELECT * FROM "{tname}"').fetchall()
            if not rows:
                counts[tname] = 0
                continue

            payloads: list[dict[str, Any]] = []
            for row in rows:
                row_dict = dict(row)
                converted: dict[str, Any] = {}
                for col in table.columns:
                    if col.name in row_dict:
                        converted[col.name] = _convert_value(col.type, row_dict[col.name])

                if model is Auction:
                    deferred_auction_links.append(
                        {
                            "id": converted["id"],
                            "current_category_id": converted.get("current_category_id"),
                            "current_auction_player_id": converted.get("current_auction_player_id"),
                            "current_highest_team_id": converted.get("current_highest_team_id"),
                        }
                    )
                    converted["current_category_id"] = None
                    converted["current_auction_player_id"] = None
                    converted["current_highest_team_id"] = None

                payloads.append(converted)

            await db.execute(table.insert(), payloads)
            counts[tname] = len(payloads)

        for link in deferred_auction_links:
            if any(
                link[k] is not None
                for k in (
                    "current_category_id",
                    "current_auction_player_id",
                    "current_highest_team_id",
                )
            ):
                await db.execute(
                    Auction.__table__.update()
                    .where(Auction.__table__.c.id == link["id"])
                    .values(
                        current_category_id=link["current_category_id"],
                        current_auction_player_id=link["current_auction_player_id"],
                        current_highest_team_id=link["current_highest_team_id"],
                    )
                )

        await db.commit()
        return counts
    finally:
        conn.close()


async def _cli_main() -> None:
    parser = argparse.ArgumentParser(description="Port local SQLite database into PostgreSQL.")
    parser.add_argument("sqlite_path", type=Path, help="Path to local_auction.db")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Truncate existing target tables before importing.",
    )
    args = parser.parse_args()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as db:
        counts = await migrate_sqlite_to_target(args.sqlite_path, db, replace=args.replace)

    print("SQLite migration complete:")
    for table_name, count in counts.items():
        print(f"  {table_name}: {count} rows")


if __name__ == "__main__":
    asyncio.run(_cli_main())
