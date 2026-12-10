import argparse
import asyncio
from typing import Dict, List, Tuple
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import Base, get_engine, get_session_factory
from app.models import (
    Auction,
    AuctionCategory,
    AuctionEvent,
    AuctionPlayer,
    AuctionStatus,
    AuditLog,
    Bid,
    IdempotencyRecord,
    Player,
    PlayerAllocation,
    PlayerCategory,
    Team,
    TeamMember,
    User,
    UserRole,
)
from app.security import hash_password

DEFAULT_PLAYERS: List[Tuple[str, str, int, str, str, str, Dict[str, str]]] = [
    # GOAT Category (4 players, start price 1000)
    ("GOAT", "Vansh Arora", 1000, "Right-hand Bat", "Right-arm Medium", "Marquee GOAT category player.", {"tier": "GOAT"}),
    ("GOAT", "Puneet Ahluwalia", 1000, "Right-hand Bat", "Right-arm Offbreak", "Marquee GOAT category player.", {"tier": "GOAT"}),
    ("GOAT", "Jatin Soni", 1000, "Right-hand Bat", "Right-arm Fast", "Marquee GOAT category player.", {"tier": "GOAT"}),
    ("GOAT", "Rahul Gupta", 1000, "Right-hand Bat", "Right-arm Offbreak", "Marquee GOAT category player.", {"tier": "GOAT"}),
    # General Players Category (24 players, start price 200)
    ("Players", "Sunny Baweja", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Ansh Jhanji", 200, "Right-hand Bat", "Right-arm Fast", "Auction pool player.", {}),
    ("Players", "Gopal Krishan", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Rohit Jain", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Bhavik Jain", 200, "Right-hand Bat", "", "Auction pool player.", {}),
    ("Players", "Ansh Gupta", 200, "Right-hand Bat", "Right-arm Fast", "Auction pool player.", {}),
    ("Players", "Manveer Singh Oberoi", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Abhishek", 200, "Right-hand Bat", "", "Auction pool player.", {}),
    ("Players", "Honey Chawla", 200, "Right-hand Bat", "", "Auction pool player.", {}),
    ("Players", "Anurag Bajaj", 200, "Right-hand Bat", "Right-arm Offbreak", "Auction pool player.", {}),
    ("Players", "Rehan", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Manik Gupta", 200, "Right-hand Bat", "Left-arm Medium", "Auction pool player.", {}),
    ("Players", "Ritish Jain", 200, "Right-hand Bat", "Right-arm Fast", "Auction pool player.", {}),
    ("Players", "Chirag Mediratta", 200, "Right-hand Bat", "Right-arm Offbreak", "Auction pool player.", {}),
    ("Players", "Vishrut Jain", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Kunal Jain", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Avdhesh Mahto", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Avinaash", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Maheshwar Gupta", 200, "Right-hand Bat", "Right-arm Offbreak", "Auction pool player.", {}),
    ("Players", "Tarun Baweja", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Gaurav Gupta", 200, "Right-hand Bat", "Left-arm Spin", "Auction pool player.", {}),
    ("Players", "Archit Jain", 200, "Right-hand Bat", "Right-arm Medium", "Auction pool player.", {}),
    ("Players", "Chaitanya", 200, "Right-hand Bat", "Right-arm Fast", "Auction pool player.", {}),
    ("Players", "Akshat Gandhi", 200, "Right-hand Bat", "Right-arm Fast", "Auction pool player.", {}),
]


async def reset_database_tables(db: AsyncSession) -> None:
    models = [
        IdempotencyRecord,
        AuditLog,
        AuctionEvent,
        PlayerAllocation,
        Bid,
        AuctionPlayer,
        AuctionCategory,
        Player,
        PlayerCategory,
        TeamMember,
        Team,
        Auction,
        User,
    ]
    if db.get_bind().dialect.name == "postgresql":
        names = ", ".join(m.__tablename__ for m in models)
        await db.execute(text(f"TRUNCATE TABLE {names} CASCADE"))
    else:
        for model in models:
            await db.execute(model.__table__.delete())
    await db.commit()


async def ensure_default_users(db: AsyncSession) -> Tuple[User, User, User, User]:
    async def _ensure_user(username: str, password: str, full_name: str, role: UserRole) -> User:
        u = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if u:
            return u
        u = User(
            username=username,
            password_hash=hash_password(password),
            full_name=full_name,
            role=role,
            is_active=True,
        )
        db.add(u)
        await db.flush()
        return u

    await _ensure_user("admin", "admin123", "Chief Auctioneer", UserRole.ADMIN)
    cap1 = await _ensure_user("captain1", "captain123", "Kanav Bajaj", UserRole.CAPTAIN)
    cap2 = await _ensure_user("captain2", "captain123", "Gorish Mediratta", UserRole.CAPTAIN)
    cap3 = await _ensure_user("captain3", "captain123", "Avish Khera", UserRole.CAPTAIN)
    cap4 = await _ensure_user("captain4", "captain123", "Chirag Verma", UserRole.CAPTAIN)
    await _ensure_user("spectator", "spectator123", "Live Spectator", UserRole.SPECTATOR)
    return cap1, cap2, cap3, cap4


async def populate_auction_sdcc_defaults(
    db: AsyncSession, auction: Auction, replace_existing: bool = False
) -> None:
    """Populate a DRAFT auction with the 4 SDCC teams/captains and 28 players (GOAT + Players)."""
    cap1, cap2, cap3, cap4 = await ensure_default_users(db)

    if replace_existing:
        existing_team_ids = [
            tid
            for tid in (
                await db.execute(select(Team.id).where(Team.auction_id == auction.id))
            ).scalars().all()
        ]
        await db.execute(delete(Player).where(Player.auction_id == auction.id))
        await db.execute(delete(PlayerCategory).where(PlayerCategory.auction_id == auction.id))
        if existing_team_ids:
            await db.execute(delete(TeamMember).where(TeamMember.team_id.in_(existing_team_ids)))
        await db.execute(delete(Team).where(Team.auction_id == auction.id))
        await db.flush()

    auction.num_teams = 4
    auction.initial_purse = 10000
    auction.base_price = 200
    auction.min_increment = 100
    auction.max_squad_size = 7
    auction.min_squad_reserve_enabled = True
    auction.randomize_categories = False

    team_defs = [
        ("Team Kanav", "TK", "#F59E0B", cap1),
        ("Team Gorish", "TG", "#3B82F6", cap2),
        ("Team Avish", "TA", "#10B981", cap3),
        ("Team Chirag", "TC", "#EF4444", cap4),
    ]
    for tname, short, color, cap_user in team_defs:
        team = Team(
            auction_id=auction.id,
            name=tname,
            short_name=short,
            color=color,
            initial_purse=10000,
            remaining_purse=10000,
            max_squad_size=7,
        )
        db.add(team)
        await db.flush()
        db.add(TeamMember(team_id=team.id, user_id=cap_user.id, role_in_team="CAPTAIN"))

    cat_names = ["GOAT", "Players"]
    cat_map: Dict[str, PlayerCategory] = {}
    for idx, cname in enumerate(cat_names, start=1):
        cat = PlayerCategory(auction_id=auction.id, name=cname, display_order=idx)
        db.add(cat)
        await db.flush()
        cat_map[cname] = cat

    for idx, (cname, fname, base_p, bat, bowl, desc, stats) in enumerate(DEFAULT_PLAYERS, start=1):
        db.add(
            Player(
                auction_id=auction.id,
                category_id=cat_map[cname].id,
                player_code=f"PLR-{idx:03d}",
                full_name=fname,
                base_price=base_p,
                batting_style=bat,
                bowling_style=bowl,
                description=desc,
                stats_json=stats,
            )
        )


async def seed_default_data(db: AsyncSession) -> str:
    await ensure_default_users(db)

    existing_auction = (await db.execute(select(Auction).limit(1))).scalar_one_or_none()
    if existing_auction:
        await db.commit()
        return existing_auction.id

    auction = Auction(
        name="SDCC Premier Cricket Auction 2026",
        status=AuctionStatus.DRAFT,
        num_teams=4,
        initial_purse=10000,
        base_price=200,
        min_increment=100,
        max_squad_size=7,  # 7 auctioned players + 1 pre-assigned Captain = 8 total per team
        bidding_duration_sec=15,
        anti_sniping_enabled=True,
        anti_sniping_threshold_sec=5,
        anti_sniping_reset_sec=15,
        min_squad_reserve_enabled=True,
        randomize_categories=False,  # GOAT category opens first
    )
    db.add(auction)
    await db.flush()

    await populate_auction_sdcc_defaults(db, auction, replace_existing=False)
    await db.commit()
    return auction.id


async def main(reset: bool = False) -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = get_session_factory()
    async with factory() as db:
        if reset:
            await reset_database_tables(db)
        auction_id = await seed_default_data(db)
        print(f"Seeded SDCC auction successfully: auction_id={auction_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed SDCC Cricket Auction data.")
    parser.add_argument("--reset", action="store_true", help="Clear existing database rows before seeding.")
    cli_args = parser.parse_args()
    asyncio.run(main(reset=cli_args.reset))
