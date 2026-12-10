import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.database import Base
from app.migrate_sqlite import migrate_sqlite_to_target
from app.models import Auction, Player, PlayerCategory, Team, User
from app.security import _extract_client_ip, validate_ws_origin
from app.seed import seed_default_data


def _fake_ws(headers: dict[str, str]):
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host="172.18.0.5"))


def test_ws_origin_same_origin_proxy_and_regex(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("WS_ALLOWED_ORIGINS", "http://localhost:8080")
    monkeypatch.setenv("ALLOW_SAME_ORIGIN_PROXY", "true")
    monkeypatch.setenv(
        "ORIGIN_REGEX",
        r"^https://[a-z0-9-]+\.trycloudflare\.com$",
    )
    get_settings.cache_clear()

    try:
        # Same-origin proxy host match
        assert validate_ws_origin(
            _fake_ws(
                {
                    "origin": "https://my-auction.example.org",
                    "x-forwarded-host": "my-auction.example.org",
                }
            )
        )
        # Matching trycloudflare regex
        assert validate_ws_origin(
            _fake_ws(
                {
                    "origin": "https://sdcc-live-123.trycloudflare.com",
                    "host": "backend:8000",
                }
            )
        )
        # Cross-origin attacker rejected
        assert not validate_ws_origin(
            _fake_ws(
                {
                    "origin": "https://evil-site.example.com",
                    "x-forwarded-host": "sdcc-live-123.trycloudflare.com",
                }
            )
        )
    finally:
        get_settings.cache_clear()


def test_extract_client_ip_prefers_forwarded_headers():
    req_cf = _fake_ws({"cf-connecting-ip": "203.0.113.42", "x-forwarded-for": "10.0.0.1"})
    assert _extract_client_ip(req_cf) == "203.0.113.42"

    req_xff = _fake_ws({"x-forwarded-for": "198.51.100.7, 172.18.0.2"})
    assert _extract_client_ip(req_xff) == "198.51.100.7"

    req_direct = _fake_ws({})
    assert _extract_client_ip(req_direct) == "172.18.0.5"


@pytest.mark.asyncio
async def test_migrate_sqlite_to_target(tmp_path: Path):
    src_path = tmp_path / "source_local.db"
    dst_path = tmp_path / "target_pg_sim.db"

    src_engine = create_async_engine(f"sqlite+aiosqlite:///{src_path.as_posix()}")
    async with src_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    src_factory = async_sessionmaker(src_engine, class_=AsyncSession, expire_on_commit=False)

    async with src_factory() as sdb:
        auction_id = await seed_default_data(sdb)
        cat = (
            await sdb.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id).limit(1))
        ).scalar_one()
        team = (await sdb.execute(select(Team).where(Team.auction_id == auction_id).limit(1))).scalar_one()
        auction = (await sdb.execute(select(Auction).where(Auction.id == auction_id))).scalar_one()
        auction.current_category_id = cat.id
        auction.current_highest_team_id = team.id
        await sdb.commit()
    await src_engine.dispose()

    dst_engine = create_async_engine(f"sqlite+aiosqlite:///{dst_path.as_posix()}")
    async with dst_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    dst_factory = async_sessionmaker(dst_engine, class_=AsyncSession, expire_on_commit=False)

    async with dst_factory() as ddb:
        counts = await migrate_sqlite_to_target(src_path, ddb, replace=True)
        assert counts["users"] == 6
        assert counts["auctions"] == 1
        assert counts["teams"] == 4
        assert counts["player_categories"] == 2
        assert counts["players"] == 28

        migrated_players = await ddb.scalar(select(func.count(Player.id)))
        migrated_users = await ddb.scalar(select(func.count(User.id)))
        migrated_auction = (await ddb.execute(select(Auction))).scalar_one()
        assert migrated_players == 28
        assert migrated_users == 6
        assert migrated_auction.current_category_id is not None
        assert migrated_auction.current_highest_team_id is not None

    await dst_engine.dispose()


@pytest.mark.asyncio
async def test_public_spectator_read_only_access(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]

    # Unauthenticated spectators can list auctions, read snapshots, analytics, and history
    assert (await client.get("/api/auctions")).status_code == 200
    snap_r = await client.get(f"/api/auctions/{auction_id}/snapshot")
    assert snap_r.status_code == 200
    assert len(snap_r.json()["all_players"]) == 28
    assert (await client.get(f"/api/auctions/{auction_id}/analytics")).status_code == 200
    assert (await client.get(f"/api/auctions/{auction_id}/history")).status_code == 200

    # Unauthenticated spectators cannot mutate or bid
    assert (await client.post(f"/api/auctions/{auction_id}/start")).status_code == 401
    team_id = snap_r.json()["teams"][0]["id"]
    assert (
        await client.post(
            f"/api/auctions/{auction_id}/bids",
            json={"team_id": team_id, "amount": 1000, "idempotency_key": "anon-bid"},
        )
    ).status_code == 401


@pytest.mark.asyncio
async def test_admin_delete_auction_cascade_and_auth(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]

    admin = (await client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})).json()
    cap1 = (await client.post("/api/auth/login", json={"username": "captain1", "password": "captain123"})).json()
    ah = {"Authorization": f"Bearer {admin['access_token']}"}
    ch1 = {"Authorization": f"Bearer {cap1['access_token']}"}

    # Unauthenticated and Captain users cannot delete auctions
    assert (await client.delete(f"/api/auctions/{auction_id}")).status_code == 401
    assert (await client.delete(f"/api/auctions/{auction_id}", headers=ch1)).status_code == 403

    # Start auction, sell a player (creating bids & PlayerAllocation rows), then delete
    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][0]['id']}/activate", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=ch1,
        json={"team_id": cap1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "del-bid-1"},
    )
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    del_res = await client.delete(f"/api/auctions/{auction_id}", headers=ah)
    assert del_res.status_code == 204
    assert (await client.get(f"/api/auctions/{auction_id}")).status_code == 404
    assert (await client.get("/api/auctions")).json() == []

    # Create a new auction and populate SDCC defaults via seed-sdcc
    created = (await client.post("/api/auctions", headers=ah, json={"name": "SDCC Live"})).json()
    seeded_res = await client.post(f"/api/auctions/{created['id']}/seed-sdcc", headers=ah)
    assert seeded_res.status_code == 200
    seeded_snap = seeded_res.json()
    assert len(seeded_snap["teams"]) == 4
    assert len(seeded_snap["all_players"]) == 28
    assert [c["name"] for c in seeded_snap["categories"]] == ["GOAT", "Players"]


