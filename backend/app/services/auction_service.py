import hashlib
import json
import logging
import random
import secrets

logger = logging.getLogger("sdcc_auction")
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import acquire_auction_write_guard, is_postgres_session
from app.models import (
    Auction,
    AuctionCategory,
    AuctionCategoryStatus,
    AuctionEvent,
    AuctionPlayer,
    AuctionPlayerStatus,
    AuctionStatus,
    AuditLog,
    Bid,
    BiddingState,
    BidStatus,
    IdempotencyRecord,
    Player,
    PlayerAllocation,
    PlayerCategory,
    Team,
    TeamMember,
    User,
    UserRole,
)
from app.schemas import (
    AuctionOut,
    AuctionPlayerOut,
    AuctionSnapshotOut,
    BidOut,
    CategoryOut,
    PlaceBidRequest,
    SquadPlayerSummary,
    TeamStateOut,
)
from app.ws_manager import ws_manager


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _for_update(stmt, db: AsyncSession):
    if is_postgres_session(db):
        return stmt.with_for_update()
    return stmt


async def _record_event(
    db: AsyncSession,
    auction: Auction,
    event_type: str,
    payload: Dict[str, Any],
    actor_user_id: Optional[str] = None,
) -> AuctionEvent:
    ev = AuctionEvent(
        auction_id=auction.id,
        auction_version=auction.version,
        event_type=event_type,
        payload_json=payload,
        actor_user_id=actor_user_id,
    )
    db.add(ev)
    return ev


async def _record_audit(
    db: AsyncSession,
    auction_id: Optional[str],
    actor_user_id: Optional[str],
    action: str,
    entity_type: str,
    entity_id: str,
    reason: Optional[str] = None,
    before_state: Optional[Dict[str, Any]] = None,
    after_state: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    log = AuditLog(
        auction_id=auction_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        reason=reason,
        before_state=before_state,
        after_state=after_state,
    )
    db.add(log)
    return log


def compute_reserve_and_max_bid(
    remaining_purse: int,
    purchased_count: int,
    max_squad_size: int,
    base_price: int,
    min_squad_reserve_enabled: bool,
) -> Tuple[int, int]:
    """
    Returns (reserve_required_after_next_buy, max_allowed_bid_for_next_player).
    If a team has 5/7 players and base_price=100, buying a 6th leaves 1 slot remaining,
    so 100 points must remain reserved after this purchase.
    """
    if purchased_count >= max_squad_size:
        return 0, 0
    if not min_squad_reserve_enabled:
        return 0, max(0, remaining_purse)
    slots_after_next_buy = max(0, max_squad_size - (purchased_count + 1))
    reserve = slots_after_next_buy * base_price
    max_bid = max(0, remaining_purse - reserve)
    return reserve, max_bid


GOAT_AUTO_ASSIGN_PRICE = 3000


def _is_goat_category(category_name: Optional[str]) -> bool:
    return bool(category_name and category_name.strip().upper() == "GOAT")


async def _get_goat_category_ids(db: AsyncSession, auction_id: str) -> List[str]:
    cats = (
        await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))
    ).scalars().all()
    return [c.id for c in cats if _is_goat_category(c.name)]


async def _get_teams_with_goat(db: AsyncSession, auction_id: str, goat_cat_ids: List[str]) -> set[str]:
    if not goat_cat_ids:
        return set()
    rows = (
        await db.execute(
            select(PlayerAllocation.team_id)
            .join(Player, Player.id == PlayerAllocation.player_id)
            .where(
                PlayerAllocation.auction_id == auction_id,
                PlayerAllocation.is_active == True,  # noqa: E712
                Player.category_id.in_(goat_cat_ids),
            )
        )
    ).scalars().all()
    return set(rows)


async def _mark_category_completed_if_done(
    db: AsyncSession, auction_id: str, category_id: str, round_number: int
) -> None:
    remaining_in_cat = (
        await db.scalar(
            select(func.count(AuctionPlayer.id)).where(
                AuctionPlayer.auction_id == auction_id,
                AuctionPlayer.category_id == category_id,
                AuctionPlayer.round_number == round_number,
                AuctionPlayer.status.in_(
                    [AuctionPlayerStatus.UPCOMING, AuctionPlayerStatus.LIVE, AuctionPlayerStatus.EXPIRED]
                ),
            )
        )
        or 0
    )
    if remaining_in_cat == 0:
        ac = (
            await db.execute(
                select(AuctionCategory).where(
                    AuctionCategory.auction_id == auction_id,
                    AuctionCategory.category_id == category_id,
                    AuctionCategory.round_number == round_number,
                )
            )
        ).scalar_one_or_none()
        if ac:
            ac.status = AuctionCategoryStatus.COMPLETED


def get_bid_increment_for_category(auction: Auction, category_name: Optional[str]) -> int:
    """GOAT category increments by 100 pts only; all other categories use auction.min_increment."""
    if _is_goat_category(category_name):
        return 100
    return auction.min_increment


def _serialize_auction(a: Auction) -> AuctionOut:
    return AuctionOut(
        id=a.id,
        name=a.name,
        status=a.status.value,
        num_teams=a.num_teams,
        initial_purse=a.initial_purse,
        base_price=a.base_price,
        min_increment=a.min_increment,
        max_squad_size=a.max_squad_size,
        bidding_duration_sec=a.bidding_duration_sec,
        anti_sniping_enabled=a.anti_sniping_enabled,
        anti_sniping_threshold_sec=a.anti_sniping_threshold_sec,
        anti_sniping_reset_sec=a.anti_sniping_reset_sec,
        min_squad_reserve_enabled=a.min_squad_reserve_enabled,
        randomize_categories=a.randomize_categories,
        current_round=a.current_round,
        current_category_id=a.current_category_id,
        current_auction_player_id=a.current_auction_player_id,
        current_highest_bid=a.current_highest_bid,
        current_highest_team_id=a.current_highest_team_id,
        bidding_state=a.bidding_state.value,
        bidding_deadline_at=ensure_utc(a.bidding_deadline_at),
        paused_remaining_ms=a.paused_remaining_ms,
        version=a.version,
        started_at=ensure_utc(a.started_at),
        completed_at=ensure_utc(a.completed_at),
        created_at=ensure_utc(a.created_at) or utcnow(),
    )


async def _get_auction_or_404(db: AsyncSession, auction_id: str, lock: bool = False) -> Auction:
    stmt = select(Auction).where(Auction.id == auction_id)
    if lock:
        stmt = _for_update(stmt, db)
    res = await db.execute(stmt)
    auction = res.scalar_one_or_none()
    if not auction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Auction not found")
    return auction


async def build_auction_snapshot(db: AsyncSession, auction_id: str) -> AuctionSnapshotOut:
    auction = await _get_auction_or_404(db, auction_id)

    # Categories & current round AuctionCategory metadata
    cats_res = await db.execute(
        select(PlayerCategory)
        .where(PlayerCategory.auction_id == auction_id)
        .order_by(PlayerCategory.display_order.asc(), PlayerCategory.name.asc())
    )
    cats = list(cats_res.scalars().all())
    cat_map = {c.id: c for c in cats}

    ac_res = await db.execute(
        select(AuctionCategory).where(
            AuctionCategory.auction_id == auction_id,
            AuctionCategory.round_number == auction.current_round,
        )
    )
    ac_map = {ac.category_id: ac for ac in ac_res.scalars().all()}

    p_counts_res = await db.execute(
        select(Player.category_id, func.count(Player.id))
        .where(Player.auction_id == auction_id)
        .group_by(Player.category_id)
    )
    p_counts = {cid: cnt for cid, cnt in p_counts_res.all()}

    categories_out: List[CategoryOut] = []
    # Sort by AuctionCategory activation_order if available, else display_order
    sorted_cats = sorted(
        cats,
        key=lambda c: (
            ac_map[c.id].activation_order if c.id in ac_map else c.display_order,
            c.display_order,
            c.name,
        ),
    )
    for c in sorted_cats:
        ac = ac_map.get(c.id)
        categories_out.append(
            CategoryOut(
                id=c.id,
                auction_id=c.auction_id,
                name=c.name,
                display_order=ac.activation_order if ac else c.display_order,
                player_count=p_counts.get(c.id, 0),
                status=ac.status.value if ac else AuctionCategoryStatus.PENDING.value,
                sequence_locked=ac.sequence_locked if ac else False,
                sequence_generated_at=ensure_utc(ac.sequence_generated_at) if ac else None,
            )
        )

    # Teams, captains, allocations
    teams_res = await db.execute(
        select(Team).where(Team.auction_id == auction_id).order_by(Team.created_at.asc(), Team.name.asc())
    )
    teams = list(teams_res.scalars().all())
    team_map = {t.id: t for t in teams}

    tm_res = await db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id.in_([t.id for t in teams]) if teams else False)
    )
    captain_by_team: Dict[str, User] = {}
    for tm, user in tm_res.all():
        if tm.role_in_team == "CAPTAIN" or tm.team_id not in captain_by_team:
            captain_by_team[tm.team_id] = user

    alloc_res = await db.execute(
        select(PlayerAllocation, Player)
        .join(Player, Player.id == PlayerAllocation.player_id)
        .where(
            PlayerAllocation.auction_id == auction_id,
            PlayerAllocation.is_active == True,  # noqa: E712
        )
        .order_by(PlayerAllocation.allocated_at.asc())
    )
    squad_by_team: Dict[str, List[SquadPlayerSummary]] = {t.id: [] for t in teams}
    cat_counts_by_team: Dict[str, Dict[str, int]] = {
        t.id: {c.name: 0 for c in cats} for t in teams
    }
    for alloc, player in alloc_res.all():
        cat_name = cat_map[player.category_id].name if player.category_id in cat_map else "Unknown"
        squad_by_team.setdefault(alloc.team_id, []).append(
            SquadPlayerSummary(
                player_id=player.id,
                player_code=player.player_code,
                full_name=player.full_name,
                category_id=player.category_id,
                category_name=cat_name,
                purchase_price=alloc.purchase_price,
                round_number=alloc.round_number,
                photo_url=player.photo_url,
                batting_style=player.batting_style,
                bowling_style=player.bowling_style,
            )
        )
        cat_counts_by_team.setdefault(alloc.team_id, {})
        cat_counts_by_team[alloc.team_id][cat_name] = cat_counts_by_team[alloc.team_id].get(cat_name, 0) + 1

    teams_out: List[TeamStateOut] = []
    for t in teams:
        squad = squad_by_team.get(t.id, [])
        purchased_count = len(squad)
        available_slots = max(0, t.max_squad_size - purchased_count)
        reserve_req, max_allowed = compute_reserve_and_max_bid(
            t.remaining_purse,
            purchased_count,
            t.max_squad_size,
            auction.base_price,
            auction.min_squad_reserve_enabled,
        )
        cap = captain_by_team.get(t.id)
        teams_out.append(
            TeamStateOut(
                id=t.id,
                auction_id=t.auction_id,
                name=t.name,
                short_name=t.short_name,
                color=t.color,
                logo_url=t.logo_url,
                captain_user_id=cap.id if cap else None,
                captain_name=cap.full_name if cap else None,
                initial_purse=t.initial_purse,
                remaining_purse=t.remaining_purse,
                max_squad_size=t.max_squad_size,
                purchased_count=purchased_count,
                available_slots=available_slots,
                reserve_required=reserve_req,
                max_allowed_bid=max_allowed,
                category_counts=cat_counts_by_team.get(t.id, {}),
                squad=squad,
            )
        )

    # AuctionPlayers for current round (and fallback if DRAFT with only Player records)
    ap_res = await db.execute(
        select(AuctionPlayer, Player)
        .join(Player, Player.id == AuctionPlayer.player_id)
        .where(
            AuctionPlayer.auction_id == auction_id,
            AuctionPlayer.round_number == auction.current_round,
        )
        .order_by(
            AuctionPlayer.sequence_order.asc().nulls_last(),
            Player.player_code.asc(),
        )
    )
    ap_rows = ap_res.all()

    def _to_ap_out(ap: AuctionPlayer, p: Player) -> AuctionPlayerOut:
        wt = team_map.get(ap.winning_team_id) if ap.winning_team_id else None
        return AuctionPlayerOut(
            auction_player_id=ap.id,
            player_id=p.id,
            player_code=p.player_code,
            full_name=p.full_name,
            category_id=p.category_id,
            category_name=cat_map[p.category_id].name if p.category_id in cat_map else "Unknown",
            photo_url=p.photo_url,
            base_price=p.base_price,
            batting_style=p.batting_style,
            bowling_style=p.bowling_style,
            description=p.description,
            stats_json=p.stats_json or {},
            round_number=ap.round_number,
            sequence_order=ap.sequence_order,
            status=ap.status.value,
            sold_price=ap.sold_price,
            winning_team_id=ap.winning_team_id,
            winning_team_name=wt.name if wt else None,
        )

    all_players_out: List[AuctionPlayerOut] = [_to_ap_out(ap, p) for ap, p in ap_rows]
    if not all_players_out:
        # Before auction starts, show base players
        p_res = await db.execute(
            select(Player).where(Player.auction_id == auction_id).order_by(Player.player_code.asc())
        )
        for p in p_res.scalars().all():
            all_players_out.append(
                AuctionPlayerOut(
                    auction_player_id=p.id,
                    player_id=p.id,
                    player_code=p.player_code,
                    full_name=p.full_name,
                    category_id=p.category_id,
                    category_name=cat_map[p.category_id].name if p.category_id in cat_map else "Unknown",
                    photo_url=p.photo_url,
                    base_price=p.base_price,
                    batting_style=p.batting_style,
                    bowling_style=p.bowling_style,
                    description=p.description,
                    stats_json=p.stats_json or {},
                    round_number=1,
                    sequence_order=None,
                    status=AuctionPlayerStatus.UPCOMING.value,
                )
            )

    current_player_out: Optional[AuctionPlayerOut] = None
    next_required_bid: Optional[int] = None
    if auction.current_auction_player_id:
        for ap_out in all_players_out:
            if ap_out.auction_player_id == auction.current_auction_player_id:
                current_player_out = ap_out
                break
        if current_player_out:
            if auction.current_highest_team_id is None or auction.current_highest_bid is None:
                next_required_bid = current_player_out.base_price
            else:
                bid_inc = get_bid_increment_for_category(auction, current_player_out.category_name)
                next_required_bid = auction.current_highest_bid + bid_inc

    current_cat_seq: List[AuctionPlayerOut] = []
    if auction.current_category_id:
        current_cat_seq = [
            ap_out
            for ap_out in all_players_out
            if ap_out.category_id == auction.current_category_id
        ]
        current_cat_seq.sort(key=lambda x: (x.sequence_order is None, x.sequence_order or 999999, x.player_code))

    # Recent bids (latest 40)
    bids_stmt = (
        select(Bid, Player.full_name)
        .join(AuctionPlayer, AuctionPlayer.id == Bid.auction_player_id)
        .join(Player, Player.id == AuctionPlayer.player_id)
        .where(Bid.auction_id == auction_id)
        .order_by(Bid.created_at.desc())
        .limit(40)
    )
    bids_res = await db.execute(bids_stmt)
    recent_bids: List[BidOut] = []
    for b, pname in bids_res.all():
        t = team_map.get(b.team_id)
        recent_bids.append(
            BidOut(
                id=b.id,
                auction_id=b.auction_id,
                auction_player_id=b.auction_player_id,
                player_name=pname,
                team_id=b.team_id,
                team_name=t.name if t else "Unknown",
                team_short_name=t.short_name if t else "???",
                team_color=t.color if t else "#64748B",
                captain_user_id=b.captain_user_id,
                amount=b.amount,
                round_number=b.round_number,
                status=b.status.value,
                rejection_reason=b.rejection_reason,
                auction_version=b.auction_version,
                created_at=ensure_utc(b.created_at) or utcnow(),
            )
        )

    return AuctionSnapshotOut(
        server_time=utcnow(),
        auction=_serialize_auction(auction),
        categories=categories_out,
        teams=teams_out,
        current_player=current_player_out,
        next_required_bid=next_required_bid,
        current_category_sequence=current_cat_seq,
        recent_bids=recent_bids,
        all_players=all_players_out,
        connected_participants=ws_manager.get_participants(auction_id),
    )


async def ensure_round_setup(db: AsyncSession, auction: Auction, round_number: int) -> None:
    """Ensure AuctionCategory and AuctionPlayer rows exist for round 1 (or specified round)."""
    cats_res = await db.execute(
        select(PlayerCategory)
        .where(PlayerCategory.auction_id == auction.id)
        .order_by(PlayerCategory.display_order.asc(), PlayerCategory.name.asc())
    )
    cats = list(cats_res.scalars().all())
    existing_ac_res = await db.execute(
        select(AuctionCategory).where(
            AuctionCategory.auction_id == auction.id,
            AuctionCategory.round_number == round_number,
        )
    )
    existing_ac_cat_ids = {ac.category_id for ac in existing_ac_res.scalars().all()}

    ordered_cats = list(cats)
    if auction.randomize_categories and round_number == 1 and not existing_ac_cat_ids:
        rng = random.Random(secrets.token_hex(16))
        rng.shuffle(ordered_cats)

    for idx, cat in enumerate(ordered_cats, start=1):
        if cat.id not in existing_ac_cat_ids:
            db.add(
                AuctionCategory(
                    auction_id=auction.id,
                    category_id=cat.id,
                    round_number=round_number,
                    activation_order=idx,
                    status=AuctionCategoryStatus.PENDING,
                )
            )

    if round_number == 1:
        players_res = await db.execute(select(Player).where(Player.auction_id == auction.id))
        existing_ap_res = await db.execute(
            select(AuctionPlayer.player_id).where(
                AuctionPlayer.auction_id == auction.id,
                AuctionPlayer.round_number == 1,
            )
        )
        existing_p_ids = set(existing_ap_res.scalars().all())
        for p in players_res.scalars().all():
            if p.id not in existing_p_ids:
                db.add(
                    AuctionPlayer(
                        auction_id=auction.id,
                        player_id=p.id,
                        category_id=p.category_id,
                        round_number=1,
                        status=AuctionPlayerStatus.UPCOMING,
                    )
                )
    await db.flush()


async def start_auction(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.DRAFT:
            raise HTTPException(status_code=409, detail=f"Auction cannot be started from status {auction.status.value}")

        teams_cnt = await db.scalar(select(func.count(Team.id)).where(Team.auction_id == auction_id))
        players_cnt = await db.scalar(select(func.count(Player.id)).where(Player.auction_id == auction_id))
        if (teams_cnt or 0) < 2:
            raise HTTPException(status_code=400, detail="At least 2 teams are required to start an auction")
        if (players_cnt or 0) < 1:
            raise HTTPException(status_code=400, detail="At least 1 player is required to start an auction")

        await ensure_round_setup(db, auction, round_number=1)
        auction.status = AuctionStatus.LIVE
        auction.started_at = utcnow()
        auction.version += 1
        await _record_event(
            db,
            auction,
            "AUCTION_STARTED",
            {"auction_name": auction.name, "round_number": auction.current_round},
            actor.id,
        )
        await _record_audit(
            db, auction.id, actor.id, "AUCTION_STARTED", "Auction", auction.id, after_state={"status": "LIVE"}
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "AUCTION_STARTED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def pause_auction(
    db: AsyncSession, auction_id: str, actor: User, reason: Optional[str] = None
) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.LIVE:
            raise HTTPException(status_code=409, detail="Auction is not currently LIVE")

        now = utcnow()
        if auction.bidding_state == BiddingState.ACTIVE and auction.bidding_deadline_at:
            deadline = ensure_utc(auction.bidding_deadline_at)
            rem_ms = max(0, int((deadline - now).total_seconds() * 1000))
            auction.paused_remaining_ms = rem_ms
            auction.bidding_deadline_at = None
            auction.bidding_state = BiddingState.PAUSED

        auction.status = AuctionStatus.PAUSED
        auction.version += 1
        await _record_event(
            db,
            auction,
            "AUCTION_PAUSED",
            {"reason": reason, "paused_remaining_ms": auction.paused_remaining_ms},
            actor.id,
        )
        await _record_audit(db, auction.id, actor.id, "AUCTION_PAUSED", "Auction", auction.id, reason=reason)
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "AUCTION_PAUSED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def resume_auction(
    db: AsyncSession, auction_id: str, actor: User, reason: Optional[str] = None
) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.PAUSED:
            raise HTTPException(status_code=409, detail="Auction is not PAUSED")

        now = utcnow()
        if auction.bidding_state == BiddingState.PAUSED:
            rem_ms = auction.paused_remaining_ms or 0
            if rem_ms > 0:
                auction.bidding_deadline_at = now + timedelta(milliseconds=rem_ms)
                auction.bidding_state = BiddingState.ACTIVE
            else:
                auction.bidding_state = BiddingState.EXPIRED
                if auction.current_auction_player_id:
                    ap = await db.get(AuctionPlayer, auction.current_auction_player_id)
                    if ap:
                        ap.status = AuctionPlayerStatus.EXPIRED
            auction.paused_remaining_ms = None

        auction.status = AuctionStatus.LIVE
        auction.version += 1
        await _record_event(
            db,
            auction,
            "AUCTION_RESUMED",
            {
                "reason": reason,
                "bidding_state": auction.bidding_state.value,
                "bidding_deadline_at": auction.bidding_deadline_at.isoformat() if auction.bidding_deadline_at else None,
            },
            actor.id,
        )
        await _record_audit(db, auction.id, actor.id, "AUCTION_RESUMED", "Auction", auction.id, reason=reason)
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "AUCTION_RESUMED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def complete_auction(
    db: AsyncSession, auction_id: str, actor: User, reason: Optional[str] = None
) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.current_auction_player_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Cannot complete auction while a player is still active. Finalize SOLD/UNSOLD first.",
            )
        if auction.status not in (AuctionStatus.LIVE, AuctionStatus.PAUSED):
            raise HTTPException(status_code=409, detail=f"Cannot complete auction from {auction.status.value}")

        auction.status = AuctionStatus.COMPLETED
        auction.completed_at = utcnow()
        auction.bidding_state = BiddingState.IDLE
        auction.version += 1
        await _record_event(db, auction, "AUCTION_COMPLETED", {"reason": reason}, actor.id)
        await _record_audit(db, auction.id, actor.id, "AUCTION_COMPLETED", "Auction", auction.id, reason=reason)
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "AUCTION_COMPLETED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def delete_auction(db: AsyncSession, auction_id: str, actor: User) -> None:
    """Permanently delete an auction and all associated teams, players, bids, and allocations."""
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)

        # Break circular foreign keys from Auction -> PlayerCategory / AuctionPlayer / Team first
        auction.current_category_id = None
        auction.current_auction_player_id = None
        auction.current_highest_team_id = None
        await db.flush()

        team_ids = [
            tid
            for tid in (
                await db.execute(select(Team.id).where(Team.auction_id == auction_id))
            ).scalars().all()
        ]

        await db.execute(delete(PlayerAllocation).where(PlayerAllocation.auction_id == auction_id))
        await db.execute(delete(Bid).where(Bid.auction_id == auction_id))
        await db.execute(delete(AuctionPlayer).where(AuctionPlayer.auction_id == auction_id))
        await db.execute(delete(AuctionCategory).where(AuctionCategory.auction_id == auction_id))
        await db.execute(delete(AuctionEvent).where(AuctionEvent.auction_id == auction_id))
        await db.execute(delete(AuditLog).where(AuditLog.auction_id == auction_id))
        await db.execute(delete(Player).where(Player.auction_id == auction_id))
        await db.execute(delete(PlayerCategory).where(PlayerCategory.auction_id == auction_id))
        if team_ids:
            await db.execute(delete(TeamMember).where(TeamMember.team_id.in_(team_ids)))
        await db.execute(delete(Team).where(Team.auction_id == auction_id))
        await db.execute(delete(Auction).where(Auction.id == auction_id))
        await db.commit()

    await ws_manager.close_room(auction_id, reason="Auction deleted by administrator")


async def generate_or_get_category_sequence(
    db: AsyncSession,
    auction_id: str,
    category_id: str,
    actor: User,
    regenerate: bool = False,
    round_number: Optional[int] = None,
) -> List[AuctionPlayerOut]:
    """
    Generate (using backend cryptographically seeded Fisher-Yates shuffle) or return
    the persisted randomized sequence for a category. Never re-shuffles once locked.
    """
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        rnd = round_number or auction.current_round
        await ensure_round_setup(db, auction, rnd)

        cat = await db.get(PlayerCategory, category_id)
        if not cat or cat.auction_id != auction_id:
            raise HTTPException(status_code=404, detail="Category not found in this auction")

        ac_stmt = _for_update(
            select(AuctionCategory).where(
                AuctionCategory.auction_id == auction_id,
                AuctionCategory.category_id == category_id,
                AuctionCategory.round_number == rnd,
            ),
            db,
        )
        ac = (await db.execute(ac_stmt)).scalar_one_or_none()
        if not ac:
            raise HTTPException(status_code=404, detail="Auction category record not found")

        if ac.sequence_locked and regenerate:
            raise HTTPException(
                status_code=409,
                detail="Category sequence is locked after activation and cannot be regenerated.",
            )

        ap_res = await db.execute(
            _for_update(
                select(AuctionPlayer, Player)
                .join(Player, Player.id == AuctionPlayer.player_id)
                .where(
                    AuctionPlayer.auction_id == auction_id,
                    AuctionPlayer.category_id == category_id,
                    AuctionPlayer.round_number == rnd,
                )
                .order_by(Player.id.asc()),
                db,
            )
        )
        rows = ap_res.all()
        if not rows:
            return []

        already_assigned = all(ap.sequence_order is not None for ap, _ in rows)
        if not already_assigned or (regenerate and not ac.sequence_locked):
            # Ensure no player in this category/round has already been activated
            if any(ap.status != AuctionPlayerStatus.UPCOMING for ap, _ in rows):
                raise HTTPException(
                    status_code=409,
                    detail="Cannot shuffle category after a player has already been activated.",
                )

            # Clear existing sequence_order first to avoid unique index conflicts during update
            for ap, _ in rows:
                ap.sequence_order = None
            await db.flush()

            seed = secrets.token_hex(16)
            rng = random.Random(seed)
            shuffled = list(rows)
            rng.shuffle(shuffled)

            for idx, (ap, _) in enumerate(shuffled, start=1):
                ap.sequence_order = idx

            ac.sequence_seed = seed
            ac.sequence_generated_at = utcnow()
            if ac.status == AuctionCategoryStatus.PENDING:
                ac.status = AuctionCategoryStatus.PREVIEW

            auction.version += 1
            ordered_ids = [ap.player_id for ap, _ in shuffled]
            await _record_event(
                db,
                auction,
                "CATEGORY_SEQUENCE_GENERATED",
                {
                    "category_id": category_id,
                    "category_name": cat.name,
                    "round_number": rnd,
                    "sequence_seed": seed,
                    "player_order": ordered_ids,
                },
                actor.id,
            )
            await _record_audit(
                db,
                auction.id,
                actor.id,
                "CATEGORY_SEQUENCE_GENERATED",
                "AuctionCategory",
                ac.id,
                after_state={"seed": seed, "player_order": ordered_ids, "round": rnd},
            )
            await db.commit()
        else:
            await db.commit()

    # Return ordered sequence
    snapshot = await build_auction_snapshot(db, auction_id)
    seq = [p for p in snapshot.all_players if p.category_id == category_id]
    seq.sort(key=lambda x: (x.sequence_order is None, x.sequence_order or 999999))
    if snapshot.auction.status != AuctionStatus.DRAFT.value:
        await ws_manager.broadcast_event(
            auction_id,
            "CATEGORY_SEQUENCE_GENERATED",
            snapshot.auction.version,
            {
                "category_id": category_id,
                "sequence": [s.model_dump(mode="json") for s in seq],
            },
        )
    return seq


async def activate_category(db: AsyncSession, auction_id: str, category_id: str, actor: User) -> AuctionSnapshotOut:
    # Ensure GOAT category opens first if still un-activated and has upcoming players
    async with acquire_auction_write_guard(db, auction_id):
        pre_auction = await _get_auction_or_404(db, auction_id)
        if pre_auction.status == AuctionStatus.LIVE:
            await ensure_round_setup(db, pre_auction, pre_auction.current_round)
            cats_in_auction = (
                await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))
            ).scalars().all()
            goat_cats = [c for c in cats_in_auction if c.name.strip().upper() == "GOAT" and c.id != category_id]
            for gc in goat_cats:
                goat_ac = (
                    await db.execute(
                        select(AuctionCategory).where(
                            AuctionCategory.auction_id == auction_id,
                            AuctionCategory.category_id == gc.id,
                            AuctionCategory.round_number == pre_auction.current_round,
                        )
                    )
                ).scalar_one_or_none()
                if goat_ac and goat_ac.status == AuctionCategoryStatus.PENDING and not goat_ac.sequence_locked:
                    upcoming_goat = await db.scalar(
                        select(func.count(AuctionPlayer.id)).where(
                            AuctionPlayer.auction_id == auction_id,
                            AuctionPlayer.category_id == gc.id,
                            AuctionPlayer.round_number == pre_auction.current_round,
                            AuctionPlayer.status == AuctionPlayerStatus.UPCOMING,
                        )
                    )
                    if (upcoming_goat or 0) > 0:
                        raise HTTPException(
                            status_code=409,
                            detail="GOAT category must open first before activating other categories.",
                        )

    # Ensure sequence exists first (if not generated yet, generates it atomically)
    await generate_or_get_category_sequence(db, auction_id, category_id, actor, regenerate=False)

    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.LIVE:
            raise HTTPException(status_code=409, detail="Auction must be LIVE to activate a category")
        if auction.current_auction_player_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Cannot switch category while a player is active on the block",
            )

        ac = (
            await db.execute(
                _for_update(
                    select(AuctionCategory).where(
                        AuctionCategory.auction_id == auction_id,
                        AuctionCategory.category_id == category_id,
                        AuctionCategory.round_number == auction.current_round,
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ac:
            raise HTTPException(status_code=404, detail="Auction category not found")

        cat = await db.get(PlayerCategory, category_id)
        ac.sequence_locked = True
        ac.status = AuctionCategoryStatus.ACTIVE
        auction.current_category_id = category_id
        auction.version += 1

        await _record_event(
            db,
            auction,
            "CATEGORY_ACTIVATED",
            {
                "category_id": category_id,
                "category_name": cat.name if cat else "",
                "round_number": auction.current_round,
            },
            actor.id,
        )
        await _record_audit(
            db,
            auction.id,
            actor.id,
            "CATEGORY_ACTIVATED",
            "AuctionCategory",
            ac.id,
            after_state={"category_id": category_id, "sequence_locked": True},
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "CATEGORY_ACTIVATED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def activate_player(
    db: AsyncSession, auction_id: str, auction_player_id: str, actor: User
) -> AuctionSnapshotOut:
    # Ensure category sequence is generated before locking if not already generated
    pre_ap = await db.get(AuctionPlayer, auction_player_id)
    if pre_ap and pre_ap.auction_id == auction_id:
        await generate_or_get_category_sequence(
            db, auction_id, pre_ap.category_id, actor, regenerate=False, round_number=pre_ap.round_number
        )

    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.LIVE:
            raise HTTPException(status_code=409, detail="Auction must be LIVE to activate a player")
        if auction.current_auction_player_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Another player is currently active. Finalize SOLD/UNSOLD before activating the next player.",
            )

        ap = (
            await db.execute(
                _for_update(
                    select(AuctionPlayer).where(
                        AuctionPlayer.id == auction_player_id,
                        AuctionPlayer.auction_id == auction_id,
                        AuctionPlayer.round_number == auction.current_round,
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ap:
            raise HTTPException(status_code=404, detail="Auction player not found in current round")
        if ap.status != AuctionPlayerStatus.UPCOMING:
            raise HTTPException(status_code=409, detail=f"Player cannot be activated from status {ap.status.value}")

        # Ensure category sequence is generated and locked
        ac = (
            await db.execute(
                _for_update(
                    select(AuctionCategory).where(
                        AuctionCategory.auction_id == auction_id,
                        AuctionCategory.category_id == ap.category_id,
                        AuctionCategory.round_number == auction.current_round,
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if ac and not ac.sequence_locked:
            if not ac.sequence_generated_at:
                # Auto-generate sequence before locking
                await db.flush()
                pass
            ac.sequence_locked = True
            if ac.status in (AuctionCategoryStatus.PENDING, AuctionCategoryStatus.PREVIEW):
                ac.status = AuctionCategoryStatus.ACTIVE

        player = await db.get(Player, ap.player_id)
        cat = await db.get(PlayerCategory, ap.category_id)
        if cat and _is_goat_category(cat.name):
            all_teams = list(
                (
                    await db.execute(
                        _for_update(
                            select(Team).where(Team.auction_id == auction_id).order_by(Team.created_at.asc()),
                            db,
                        )
                    )
                )
                .scalars()
                .all()
            )
            goat_cat_ids = await _get_goat_category_ids(db, auction_id)
            teams_with_goat = await _get_teams_with_goat(db, auction_id, goat_cat_ids)
            teams_without_goat = [t for t in all_teams if t.id not in teams_with_goat]
            if len(teams_with_goat) >= 1 and len(teams_without_goat) == 1:
                target_team = teams_without_goat[0]
                existing_alloc = (
                    await db.execute(
                        select(PlayerAllocation).where(
                            PlayerAllocation.auction_id == auction_id,
                            PlayerAllocation.player_id == ap.player_id,
                            PlayerAllocation.is_active == True,  # noqa: E712
                        )
                    )
                ).scalar_one_or_none()
                purchased_count = (
                    await db.scalar(
                        select(func.count(PlayerAllocation.id)).where(
                            PlayerAllocation.auction_id == auction_id,
                            PlayerAllocation.team_id == target_team.id,
                            PlayerAllocation.is_active == True,  # noqa: E712
                        )
                    )
                    or 0
                )
                _, max_allowed = compute_reserve_and_max_bid(
                    target_team.remaining_purse,
                    purchased_count,
                    target_team.max_squad_size,
                    auction.base_price,
                    auction.min_squad_reserve_enabled,
                )
                if (
                    not existing_alloc
                    and purchased_count < target_team.max_squad_size
                    and target_team.remaining_purse >= GOAT_AUTO_ASSIGN_PRICE
                    and max_allowed >= GOAT_AUTO_ASSIGN_PRICE
                ):
                    now = utcnow()
                    target_team.remaining_purse -= GOAT_AUTO_ASSIGN_PRICE
                    ap.status = AuctionPlayerStatus.SOLD
                    ap.activated_at = now
                    ap.finalized_at = now
                    ap.sold_price = GOAT_AUTO_ASSIGN_PRICE
                    ap.winning_team_id = target_team.id

                    db.add(
                        PlayerAllocation(
                            auction_id=auction_id,
                            player_id=ap.player_id,
                            auction_player_id=ap.id,
                            team_id=target_team.id,
                            purchase_price=GOAT_AUTO_ASSIGN_PRICE,
                            round_number=auction.current_round,
                            is_active=True,
                        )
                    )

                    auction.current_category_id = ap.category_id
                    auction.current_auction_player_id = None
                    auction.current_highest_bid = None
                    auction.current_highest_team_id = None
                    auction.bidding_state = BiddingState.IDLE
                    auction.bidding_deadline_at = None
                    auction.paused_remaining_ms = None
                    auction.version += 1

                    await db.flush()
                    await _mark_category_completed_if_done(db, auction_id, ap.category_id, auction.current_round)

                    sold_payload = {
                        "auction_player_id": ap.id,
                        "player_id": ap.player_id,
                        "player_name": player.full_name if player else "",
                        "team_id": target_team.id,
                        "team_name": target_team.name,
                        "team_short_name": target_team.short_name,
                        "sold_price": GOAT_AUTO_ASSIGN_PRICE,
                        "remaining_purse": target_team.remaining_purse,
                        "auto_assigned": True,
                    }
                    await _record_event(db, auction, "PLAYER_SOLD", sold_payload, actor.id)
                    await _record_event(
                        db,
                        auction,
                        "TEAM_PURSE_UPDATED",
                        {"team_id": target_team.id, "remaining_purse": target_team.remaining_purse},
                        actor.id,
                    )
                    await _record_event(
                        db,
                        auction,
                        "SQUAD_UPDATED",
                        {"team_id": target_team.id, "player_id": ap.player_id},
                        actor.id,
                    )
                    await _record_audit(
                        db,
                        auction_id,
                        actor.id,
                        "PLAYER_AUTO_ASSIGNED_GOAT",
                        "AuctionPlayer",
                        ap.id,
                        reason="4th GOAT auto-assigned to the only team without a GOAT for 3000 pts",
                        after_state=sold_payload,
                    )
                    await db.commit()

                    snapshot = await build_auction_snapshot(db, auction_id)
                    sold_payload["snapshot"] = snapshot.model_dump(mode="json")
                    await ws_manager.broadcast_event(
                        auction_id, "PLAYER_SOLD", snapshot.auction.version, sold_payload
                    )
                    await ws_manager.broadcast_event(
                        auction_id,
                        "TEAM_PURSE_UPDATED",
                        snapshot.auction.version,
                        {"team_id": target_team.id, "remaining_purse": target_team.remaining_purse},
                    )
                    await ws_manager.broadcast_event(
                        auction_id,
                        "SQUAD_UPDATED",
                        snapshot.auction.version,
                        {"team_id": target_team.id, "player_id": ap.player_id},
                    )
                    return snapshot

        ap.status = AuctionPlayerStatus.LIVE
        ap.activated_at = utcnow()
        auction.current_category_id = ap.category_id
        auction.current_auction_player_id = ap.id
        auction.current_highest_bid = None
        auction.current_highest_team_id = None
        auction.bidding_state = BiddingState.IDLE
        auction.bidding_deadline_at = None
        auction.paused_remaining_ms = None
        auction.version += 1

        await _record_event(
            db,
            auction,
            "PLAYER_ACTIVATED",
            {
                "auction_player_id": ap.id,
                "player_id": ap.player_id,
                "player_name": player.full_name if player else "",
                "base_price": player.base_price if player else auction.base_price,
            },
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "PLAYER_ACTIVATED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def activate_next_player_in_category(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    auction = await _get_auction_or_404(db, auction_id)
    if not auction.current_category_id:
        raise HTTPException(status_code=409, detail="No active category selected")
    await generate_or_get_category_sequence(
        db, auction_id, auction.current_category_id, actor, regenerate=False, round_number=auction.current_round
    )
    next_ap = (
        await db.execute(
            select(AuctionPlayer)
            .where(
                AuctionPlayer.auction_id == auction_id,
                AuctionPlayer.category_id == auction.current_category_id,
                AuctionPlayer.round_number == auction.current_round,
                AuctionPlayer.status == AuctionPlayerStatus.UPCOMING,
            )
            .order_by(AuctionPlayer.sequence_order.asc().nulls_last())
            .limit(1)
        )
    ).scalar_one_or_none()
    if not next_ap:
        raise HTTPException(status_code=404, detail="No UPCOMING players left in the active category")
    return await activate_player(db, auction_id, next_ap.id, actor)


async def start_bidding(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.LIVE:
            raise HTTPException(status_code=409, detail="Auction must be LIVE to start bidding")
        if not auction.current_auction_player_id:
            raise HTTPException(status_code=409, detail="Activate a player before starting bidding")
        if auction.bidding_state != BiddingState.IDLE:
            raise HTTPException(status_code=409, detail=f"Cannot start bidding from state {auction.bidding_state.value}")

        now = utcnow()
        deadline = now + timedelta(seconds=auction.bidding_duration_sec)
        auction.bidding_state = BiddingState.ACTIVE
        auction.bidding_deadline_at = deadline
        auction.paused_remaining_ms = None
        auction.version += 1

        await _record_event(
            db,
            auction,
            "BIDDING_STARTED",
            {
                "auction_player_id": auction.current_auction_player_id,
                "bidding_deadline_at": deadline.isoformat(),
                "duration_sec": auction.bidding_duration_sec,
            },
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "BIDDING_STARTED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def pause_bidding(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.bidding_state != BiddingState.ACTIVE or not auction.bidding_deadline_at:
            raise HTTPException(status_code=409, detail="Bidding is not currently ACTIVE")

        now = utcnow()
        deadline = ensure_utc(auction.bidding_deadline_at)
        rem_ms = max(0, int((deadline - now).total_seconds() * 1000))
        auction.paused_remaining_ms = rem_ms
        auction.bidding_deadline_at = None
        auction.bidding_state = BiddingState.PAUSED
        auction.version += 1

        await _record_event(
            db,
            auction,
            "TIMER_UPDATED",
            {"bidding_state": "PAUSED", "paused_remaining_ms": rem_ms},
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "TIMER_UPDATED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def resume_bidding(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status != AuctionStatus.LIVE:
            raise HTTPException(status_code=409, detail="Auction must be LIVE to resume bidding")
        if auction.bidding_state != BiddingState.PAUSED:
            raise HTTPException(status_code=409, detail="Bidding is not PAUSED")

        now = utcnow()
        rem_ms = auction.paused_remaining_ms or 0
        if rem_ms > 0:
            auction.bidding_deadline_at = now + timedelta(milliseconds=rem_ms)
            auction.bidding_state = BiddingState.ACTIVE
        else:
            auction.bidding_state = BiddingState.EXPIRED
            if auction.current_auction_player_id:
                ap = await db.get(AuctionPlayer, auction.current_auction_player_id)
                if ap:
                    ap.status = AuctionPlayerStatus.EXPIRED
        auction.paused_remaining_ms = None
        auction.version += 1

        await _record_event(
            db,
            auction,
            "TIMER_UPDATED",
            {
                "bidding_state": auction.bidding_state.value,
                "bidding_deadline_at": auction.bidding_deadline_at.isoformat() if auction.bidding_deadline_at else None,
            },
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "TIMER_UPDATED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def close_bidding(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if not auction.current_auction_player_id:
            raise HTTPException(status_code=409, detail="No active player")
        if auction.bidding_state not in (BiddingState.ACTIVE, BiddingState.PAUSED, BiddingState.IDLE):
            raise HTTPException(status_code=409, detail=f"Cannot close bidding from {auction.bidding_state.value}")

        ap = await db.get(AuctionPlayer, auction.current_auction_player_id)
        if ap:
            ap.status = AuctionPlayerStatus.EXPIRED
        auction.bidding_state = BiddingState.EXPIRED
        auction.bidding_deadline_at = None
        auction.paused_remaining_ms = None
        auction.version += 1

        await _record_event(
            db,
            auction,
            "BIDDING_EXPIRED",
            {"auction_player_id": auction.current_auction_player_id, "manual_close": True},
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "BIDDING_EXPIRED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def place_bid(
    db: AsyncSession, auction_id: str, actor: User, req: PlaceBidRequest
) -> Tuple[int, Dict[str, Any]]:
    """
    Concurrency-safe atomic bid processor.
    Returns (http_status_code, response_body_dict).
    """
    endpoint_key = f"POST:/auctions/{auction_id}/bids"
    req_hash = hashlib.sha256(
        json.dumps(
            {
                "team_id": req.team_id,
                "amount": req.amount,
                "expected_version": req.expected_version,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    async with acquire_auction_write_guard(db, auction_id):
        # 1. Check idempotency record
        existing_idem = (
            await db.execute(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.idempotency_key == req.idempotency_key,
                    IdempotencyRecord.user_id == actor.id,
                    IdempotencyRecord.endpoint == endpoint_key,
                )
            )
        ).scalar_one_or_none()
        if existing_idem:
            return existing_idem.response_status, existing_idem.response_body

        # 2. Validate role & team membership
        if actor.role != UserRole.CAPTAIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only team captains can place bids")

        membership = (
            await db.execute(
                select(TeamMember).where(
                    TeamMember.team_id == req.team_id,
                    TeamMember.user_id == actor.id,
                )
            )
        ).scalar_one_or_none()
        if not membership:
            logger.warning(
                "Bid 403 team mismatch: user=%s (%s) tried team_id=%s on auction=%s",
                actor.username,
                actor.id,
                req.team_id,
                auction_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Captain is not assigned to the specified team",
            )

        # 3. Acquire deterministic row-level locks: Auction -> AuctionPlayer -> Team
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        team = (
            await db.execute(
                _for_update(
                    select(Team).where(Team.id == req.team_id, Team.auction_id == auction_id),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not team:
            raise HTTPException(status_code=404, detail="Team not found in this auction")

        ap: Optional[AuctionPlayer] = None
        player: Optional[Player] = None
        player_cat: Optional[PlayerCategory] = None
        if auction.current_auction_player_id:
            ap = (
                await db.execute(
                    _for_update(
                        select(AuctionPlayer).where(AuctionPlayer.id == auction.current_auction_player_id),
                        db,
                    )
                )
            ).scalar_one_or_none()
            if ap:
                player = await db.get(Player, ap.player_id)
                if player:
                    player_cat = await db.get(PlayerCategory, player.category_id)
        bid_increment = get_bid_increment_for_category(auction, player_cat.name if player_cat else None)

        now = utcnow()
        rejection_code: Optional[str] = None
        rejection_reason: Optional[str] = None

        # Sequential strict validations
        if auction.status != AuctionStatus.LIVE:
            rejection_code = "AUCTION_NOT_LIVE"
            rejection_reason = f"Auction is currently {auction.status.value}"
        elif not ap or not player or auction.bidding_state != BiddingState.ACTIVE:
            rejection_code = "BIDDING_NOT_ACTIVE"
            rejection_reason = f"Bidding is currently {auction.bidding_state.value}"
        elif not auction.bidding_deadline_at or now >= ensure_utc(auction.bidding_deadline_at):
            rejection_code = "BIDDING_EXPIRED"
            rejection_reason = "Bidding timer has expired"
            # Proactively mark expired if deadline passed right now
            if auction.bidding_state == BiddingState.ACTIVE:
                auction.bidding_state = BiddingState.EXPIRED
                ap.status = AuctionPlayerStatus.EXPIRED
                auction.bidding_deadline_at = None
                auction.version += 1
                await _record_event(
                    db,
                    auction,
                    "BIDDING_EXPIRED",
                    {"auction_player_id": ap.id, "expired_at": now.isoformat()},
                    None,
                )
        elif req.expected_version is not None and req.expected_version != auction.version:
            rejection_code = "STALE_VERSION"
            rejection_reason = "Auction state updated by another bid; please retry with latest state"
        elif auction.current_highest_team_id == team.id:
            rejection_code = "ALREADY_HIGHEST_BIDDER"
            rejection_reason = "Your team already holds the highest bid"
        else:
            required_amount = (
                player.base_price
                if auction.current_highest_team_id is None or auction.current_highest_bid is None
                else auction.current_highest_bid + bid_increment
            )
            if req.amount is not None and req.amount != required_amount:
                rejection_code = "STALE_BID_AMOUNT"
                rejection_reason = f"Expected next valid bid is {required_amount}, received {req.amount}"
            else:
                # Check if team already owns player
                already_owned = (
                    await db.execute(
                        select(PlayerAllocation).where(
                            PlayerAllocation.auction_id == auction_id,
                            PlayerAllocation.player_id == player.id,
                            PlayerAllocation.team_id == team.id,
                            PlayerAllocation.is_active == True,  # noqa: E712
                        )
                    )
                ).scalar_one_or_none()
                if already_owned:
                    rejection_code = "ALREADY_OWNED"
                    rejection_reason = "Team already owns this player"
                else:
                    purchased_count = (
                        await db.scalar(
                            select(func.count(PlayerAllocation.id)).where(
                                PlayerAllocation.auction_id == auction_id,
                                PlayerAllocation.team_id == team.id,
                                PlayerAllocation.is_active == True,  # noqa: E712
                            )
                        )
                        or 0
                    )
                    if purchased_count >= team.max_squad_size:
                        has_captain = (
                            await db.scalar(
                                select(func.count(TeamMember.id)).where(
                                    TeamMember.team_id == team.id,
                                    TeamMember.role_in_team == "CAPTAIN",
                                )
                            )
                            or 0
                        ) > 0
                        total_cap = team.max_squad_size + (1 if has_captain else 0)
                        rejection_code = "SQUAD_FULL"
                        rejection_reason = (
                            f"Team has already completed its {total_cap} players (maximum squad size reached)"
                        )
                    elif player_cat and _is_goat_category(player_cat.name):
                        goat_cat_ids = await _get_goat_category_ids(db, auction_id)
                        teams_with_goat = await _get_teams_with_goat(db, auction_id, goat_cat_ids)
                        if team.id in teams_with_goat:
                            rejection_code = "GOAT_ALREADY_ACQUIRED"
                            rejection_reason = (
                                "Team already has a GOAT player and is abstained from bidding in the GOAT category"
                            )
                    if not rejection_code:
                        reserve_req, max_allowed = compute_reserve_and_max_bid(
                            team.remaining_purse,
                            purchased_count,
                            team.max_squad_size,
                            auction.base_price,
                            auction.min_squad_reserve_enabled,
                        )
                        if required_amount > team.remaining_purse:
                            rejection_code = "INSUFFICIENT_PURSE"
                            rejection_reason = f"Insufficient purse ({team.remaining_purse} remaining, need {required_amount})"
                        elif required_amount > max_allowed:
                            rejection_code = "MIN_SQUAD_RESERVE"
                            rejection_reason = (
                                f"Bid violates minimum squad reserve (must retain {reserve_req} for remaining slots; "
                                f"max allowed bid is {max_allowed})"
                            )

        if rejection_code:
            if ap:
                rejected_bid = Bid(
                    auction_id=auction_id,
                    auction_player_id=ap.id,
                    team_id=team.id,
                    captain_user_id=actor.id,
                    amount=req.amount or 0,
                    round_number=auction.current_round,
                    status=BidStatus.REJECTED,
                    rejection_reason=f"{rejection_code}: {rejection_reason}",
                    idempotency_key=req.idempotency_key,
                    auction_version=auction.version,
                )
                db.add(rejected_bid)

            await db.flush()
            snap_after_reject = await build_auction_snapshot(db, auction_id)
            err_body = {
                "accepted": False,
                "error_code": rejection_code,
                "detail": rejection_reason,
                "snapshot": snap_after_reject.model_dump(mode="json"),
            }
            db.add(
                IdempotencyRecord(
                    idempotency_key=req.idempotency_key,
                    user_id=actor.id,
                    endpoint=endpoint_key,
                    request_hash=req_hash,
                    response_status=status.HTTP_409_CONFLICT,
                    response_body=err_body,
                )
            )
            await db.commit()

            # Notify captain (and feed) of rejected attempt without advancing version
            await ws_manager.broadcast_user_targeted_event(
                auction_id,
                actor.id,
                "BID_REJECTED",
                snap_after_reject.auction.version,
                err_body,
            )
            return status.HTTP_409_CONFLICT, err_body

        # Accepted bid!
        assert ap is not None and player is not None
        accepted_amount = (
            player.base_price
            if auction.current_highest_team_id is None or auction.current_highest_bid is None
            else auction.current_highest_bid + bid_increment
        )

        # Timer reset calculation
        deadline_utc = ensure_utc(auction.bidding_deadline_at)
        remaining_sec = (deadline_utc - now).total_seconds() if deadline_utc else 0
        if auction.anti_sniping_enabled and remaining_sec <= auction.anti_sniping_threshold_sec:
            reset_sec = auction.anti_sniping_reset_sec
        else:
            reset_sec = auction.bidding_duration_sec

        new_deadline = now + timedelta(seconds=reset_sec)
        auction.current_highest_bid = accepted_amount
        auction.current_highest_team_id = team.id
        auction.bidding_deadline_at = new_deadline
        auction.version += 1

        accepted_bid = Bid(
            auction_id=auction_id,
            auction_player_id=ap.id,
            team_id=team.id,
            captain_user_id=actor.id,
            amount=accepted_amount,
            round_number=auction.current_round,
            status=BidStatus.ACCEPTED,
            idempotency_key=req.idempotency_key,
            auction_version=auction.version,
        )
        db.add(accepted_bid)
        await _record_event(
            db,
            auction,
            "BID_ACCEPTED",
            {
                "bid_id": accepted_bid.id,
                "auction_player_id": ap.id,
                "player_name": player.full_name,
                "team_id": team.id,
                "team_name": team.name,
                "team_short_name": team.short_name,
                "amount": accepted_amount,
                "bidding_deadline_at": new_deadline.isoformat(),
                "anti_sniping_triggered": remaining_sec <= auction.anti_sniping_threshold_sec,
            },
            actor.id,
        )
        await db.flush()
        snapshot = await build_auction_snapshot(db, auction_id)
        ok_body = {
            "accepted": True,
            "bid_id": accepted_bid.id,
            "amount": accepted_amount,
            "team_id": team.id,
            "auction_version": auction.version,
            "bidding_deadline_at": new_deadline.isoformat(),
            "snapshot": snapshot.model_dump(mode="json"),
        }
        db.add(
            IdempotencyRecord(
                idempotency_key=req.idempotency_key,
                user_id=actor.id,
                endpoint=endpoint_key,
                request_hash=req_hash,
                response_status=status.HTTP_200_OK,
                response_body=ok_body,
            )
        )
        await db.commit()

    # Broadcast ONLY after commit succeeds
    await ws_manager.broadcast_event(
        auction_id,
        "BID_ACCEPTED",
        snapshot.auction.version,
        {
            "bid_id": ok_body["bid_id"],
            "team_id": team.id,
            "team_name": team.name,
            "team_short_name": team.short_name,
            "amount": accepted_amount,
            "bidding_deadline_at": new_deadline.isoformat(),
            "snapshot": snapshot.model_dump(mode="json"),
        },
    )
    await ws_manager.broadcast_event(
        auction_id,
        "TIMER_UPDATED",
        snapshot.auction.version,
        {
            "bidding_state": "ACTIVE",
            "bidding_deadline_at": new_deadline.isoformat(),
        },
    )
    return status.HTTP_200_OK, ok_body


async def finalize_sold(db: AsyncSession, auction_id: str, actor: User) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if not auction.current_auction_player_id:
            raise HTTPException(status_code=409, detail="No active player to finalize")

        ap = (
            await db.execute(
                _for_update(
                    select(AuctionPlayer).where(AuctionPlayer.id == auction.current_auction_player_id),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ap or ap.status not in (AuctionPlayerStatus.LIVE, AuctionPlayerStatus.EXPIRED):
            raise HTTPException(status_code=409, detail="Player is not in a finalizable state")

        if not auction.current_highest_team_id or auction.current_highest_bid is None:
            raise HTTPException(status_code=409, detail="Cannot finalize SOLD without a highest bidder")

        team = (
            await db.execute(
                _for_update(
                    select(Team).where(Team.id == auction.current_highest_team_id),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not team:
            raise HTTPException(status_code=404, detail="Winning team not found")

        winning_price = auction.current_highest_bid
        purchased_count = (
            await db.scalar(
                select(func.count(PlayerAllocation.id)).where(
                    PlayerAllocation.auction_id == auction_id,
                    PlayerAllocation.team_id == team.id,
                    PlayerAllocation.is_active == True,  # noqa: E712
                )
            )
            or 0
        )
        if purchased_count >= team.max_squad_size:
            raise HTTPException(status_code=409, detail="Winning team squad is already full")

        _, max_allowed = compute_reserve_and_max_bid(
            team.remaining_purse,
            purchased_count,
            team.max_squad_size,
            auction.base_price,
            auction.min_squad_reserve_enabled,
        )
        if winning_price > team.remaining_purse or winning_price > max_allowed:
            raise HTTPException(status_code=409, detail="Winning team no longer meets purse/reserve requirements")

        existing_alloc = (
            await db.execute(
                select(PlayerAllocation).where(
                    PlayerAllocation.auction_id == auction_id,
                    PlayerAllocation.player_id == ap.player_id,
                    PlayerAllocation.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if existing_alloc:
            raise HTTPException(status_code=409, detail="Player already has an active team allocation")

        now = utcnow()
        team.remaining_purse -= winning_price
        ap.status = AuctionPlayerStatus.SOLD
        ap.finalized_at = now
        ap.sold_price = winning_price
        ap.winning_team_id = team.id

        alloc = PlayerAllocation(
            auction_id=auction_id,
            player_id=ap.player_id,
            auction_player_id=ap.id,
            team_id=team.id,
            purchase_price=winning_price,
            round_number=auction.current_round,
            is_active=True,
        )
        db.add(alloc)

        # Clear current player on auction block
        cat_id = ap.category_id
        auction.current_auction_player_id = None
        auction.current_highest_bid = None
        auction.current_highest_team_id = None
        auction.bidding_state = BiddingState.IDLE
        auction.bidding_deadline_at = None
        auction.paused_remaining_ms = None
        auction.version += 1

        # Mark category COMPLETED if all players in category & round are finalized
        await _mark_category_completed_if_done(db, auction_id, cat_id, auction.current_round)

        player = await db.get(Player, ap.player_id)
        sold_payload = {
            "auction_player_id": ap.id,
            "player_id": ap.player_id,
            "player_name": player.full_name if player else "",
            "team_id": team.id,
            "team_name": team.name,
            "team_short_name": team.short_name,
            "sold_price": winning_price,
            "remaining_purse": team.remaining_purse,
        }
        await _record_event(db, auction, "PLAYER_SOLD", sold_payload, actor.id)
        await _record_event(
            db,
            auction,
            "TEAM_PURSE_UPDATED",
            {"team_id": team.id, "remaining_purse": team.remaining_purse},
            actor.id,
        )
        await _record_event(
            db,
            auction,
            "SQUAD_UPDATED",
            {"team_id": team.id, "player_id": ap.player_id},
            actor.id,
        )
        await _record_audit(
            db,
            auction_id,
            actor.id,
            "PLAYER_SOLD",
            "AuctionPlayer",
            ap.id,
            after_state=sold_payload,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    sold_payload["snapshot"] = snapshot.model_dump(mode="json")
    await ws_manager.broadcast_event(auction_id, "PLAYER_SOLD", snapshot.auction.version, sold_payload)
    await ws_manager.broadcast_event(
        auction_id,
        "TEAM_PURSE_UPDATED",
        snapshot.auction.version,
        {"team_id": team.id, "remaining_purse": team.remaining_purse},
    )
    await ws_manager.broadcast_event(
        auction_id,
        "SQUAD_UPDATED",
        snapshot.auction.version,
        {"team_id": team.id, "player_id": ap.player_id},
    )
    return snapshot


async def finalize_unsold(
    db: AsyncSession, auction_id: str, actor: User, reason: Optional[str] = None
) -> AuctionSnapshotOut:
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if not auction.current_auction_player_id:
            raise HTTPException(status_code=409, detail="No active player to mark UNSOLD")

        ap = (
            await db.execute(
                _for_update(
                    select(AuctionPlayer).where(AuctionPlayer.id == auction.current_auction_player_id),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ap or ap.status not in (AuctionPlayerStatus.LIVE, AuctionPlayerStatus.EXPIRED):
            raise HTTPException(status_code=409, detail="Player is not in a finalizable state")

        if auction.current_highest_team_id is not None and not reason:
            raise HTTPException(
                status_code=409,
                detail="Player has an active bid. Provide an explicit override reason to mark UNSOLD.",
            )

        now = utcnow()
        cat_id = ap.category_id
        ap.status = AuctionPlayerStatus.UNSOLD
        ap.finalized_at = now
        ap.sold_price = None
        ap.winning_team_id = None

        auction.current_auction_player_id = None
        auction.current_highest_bid = None
        auction.current_highest_team_id = None
        auction.bidding_state = BiddingState.IDLE
        auction.bidding_deadline_at = None
        auction.paused_remaining_ms = None
        auction.version += 1

        await _mark_category_completed_if_done(db, auction_id, cat_id, auction.current_round)

        player = await db.get(Player, ap.player_id)
        unsold_payload = {
            "auction_player_id": ap.id,
            "player_id": ap.player_id,
            "player_name": player.full_name if player else "",
            "reason": reason,
        }
        await _record_event(db, auction, "PLAYER_UNSOLD", unsold_payload, actor.id)
        if reason:
            await _record_audit(
                db,
                auction_id,
                actor.id,
                "PLAYER_UNSOLD_OVERRIDE",
                "AuctionPlayer",
                ap.id,
                reason=reason,
                after_state=unsold_payload,
            )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    unsold_payload["snapshot"] = snapshot.model_dump(mode="json")
    await ws_manager.broadcast_event(auction_id, "PLAYER_UNSOLD", snapshot.auction.version, unsold_payload)
    return snapshot


async def reopen_player(
    db: AsyncSession, auction_id: str, auction_player_id: str, reason: str, actor: User
) -> AuctionSnapshotOut:
    """Explicitly authorized admin correction workflow to reopen a SOLD or UNSOLD player."""
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.status == AuctionStatus.COMPLETED:
            raise HTTPException(status_code=409, detail="Cannot reopen player on a COMPLETED auction")
        if auction.current_auction_player_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Finalize the currently active player before reopening another player",
            )

        ap = (
            await db.execute(
                _for_update(
                    select(AuctionPlayer).where(
                        AuctionPlayer.id == auction_player_id,
                        AuctionPlayer.auction_id == auction_id,
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ap or ap.status not in (AuctionPlayerStatus.SOLD, AuctionPlayerStatus.UNSOLD):
            raise HTTPException(status_code=409, detail="Only SOLD or UNSOLD players can be reopened")

        before = {
            "status": ap.status.value,
            "sold_price": ap.sold_price,
            "winning_team_id": ap.winning_team_id,
        }

        refunded_team_id: Optional[str] = None
        if ap.status == AuctionPlayerStatus.SOLD:
            alloc = (
                await db.execute(
                    _for_update(
                        select(PlayerAllocation).where(
                            PlayerAllocation.auction_id == auction_id,
                            PlayerAllocation.player_id == ap.player_id,
                            PlayerAllocation.is_active == True,  # noqa: E712
                        ),
                        db,
                    )
                )
            ).scalar_one_or_none()
            if alloc:
                team = (
                    await db.execute(_for_update(select(Team).where(Team.id == alloc.team_id), db))
                ).scalar_one_or_none()
                if team:
                    team.remaining_purse += alloc.purchase_price
                    refunded_team_id = team.id
                alloc.is_active = False

        ap.status = AuctionPlayerStatus.LIVE
        ap.sold_price = None
        ap.winning_team_id = None
        ap.finalized_at = None
        ap.activated_at = utcnow()

        auction.current_round = ap.round_number
        auction.current_category_id = ap.category_id
        auction.current_auction_player_id = ap.id
        auction.current_highest_bid = None
        auction.current_highest_team_id = None
        auction.bidding_state = BiddingState.IDLE
        auction.bidding_deadline_at = None
        auction.paused_remaining_ms = None
        auction.version += 1

        ac = (
            await db.execute(
                select(AuctionCategory).where(
                    AuctionCategory.auction_id == auction_id,
                    AuctionCategory.category_id == ap.category_id,
                    AuctionCategory.round_number == ap.round_number,
                )
            )
        ).scalar_one_or_none()
        if ac:
            ac.status = AuctionCategoryStatus.ACTIVE

        await _record_audit(
            db,
            auction_id,
            actor.id,
            "PLAYER_REOPENED",
            "AuctionPlayer",
            ap.id,
            reason=reason,
            before_state=before,
            after_state={"status": "LIVE", "refunded_team_id": refunded_team_id},
        )
        await _record_event(
            db,
            auction,
            "PLAYER_ACTIVATED",
            {"auction_player_id": ap.id, "reopened": True, "reason": reason},
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "PLAYER_ACTIVATED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def override_player_sold(
    db: AsyncSession,
    auction_id: str,
    auction_player_id: str,
    target_team_id: str,
    price: int,
    reason: str,
    actor: User,
) -> AuctionSnapshotOut:
    """Exceptional admin override to assign a player directly to a team with full audit logging."""
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        ap = (
            await db.execute(
                _for_update(
                    select(AuctionPlayer).where(
                        AuctionPlayer.id == auction_player_id,
                        AuctionPlayer.auction_id == auction_id,
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if not ap:
            raise HTTPException(status_code=404, detail="AuctionPlayer not found")

        target_team = (
            await db.execute(
                _for_update(select(Team).where(Team.id == target_team_id, Team.auction_id == auction_id), db)
            )
        ).scalar_one_or_none()
        if not target_team:
            raise HTTPException(status_code=404, detail="Target team not found")

        before = {
            "status": ap.status.value,
            "sold_price": ap.sold_price,
            "winning_team_id": ap.winning_team_id,
        }

        # Refund any previous active allocation
        prev_alloc = (
            await db.execute(
                _for_update(
                    select(PlayerAllocation).where(
                        PlayerAllocation.auction_id == auction_id,
                        PlayerAllocation.player_id == ap.player_id,
                        PlayerAllocation.is_active == True,  # noqa: E712
                    ),
                    db,
                )
            )
        ).scalar_one_or_none()
        if prev_alloc:
            if prev_alloc.team_id == target_team.id:
                target_team.remaining_purse += prev_alloc.purchase_price
            else:
                old_team = (
                    await db.execute(_for_update(select(Team).where(Team.id == prev_alloc.team_id), db))
                ).scalar_one_or_none()
                if old_team:
                    old_team.remaining_purse += prev_alloc.purchase_price
            prev_alloc.is_active = False
            await db.flush()

        purchased_count = (
            await db.scalar(
                select(func.count(PlayerAllocation.id)).where(
                    PlayerAllocation.auction_id == auction_id,
                    PlayerAllocation.team_id == target_team.id,
                    PlayerAllocation.is_active == True,  # noqa: E712
                )
            )
            or 0
        )
        if purchased_count >= target_team.max_squad_size:
            raise HTTPException(status_code=409, detail="Target team has reached squad capacity")
        if price > target_team.remaining_purse:
            raise HTTPException(status_code=409, detail="Target team has insufficient purse for override price")

        target_team.remaining_purse -= price
        ap.status = AuctionPlayerStatus.SOLD
        ap.sold_price = price
        ap.winning_team_id = target_team.id
        ap.finalized_at = utcnow()

        db.add(
            PlayerAllocation(
                auction_id=auction_id,
                player_id=ap.player_id,
                auction_player_id=ap.id,
                team_id=target_team.id,
                purchase_price=price,
                round_number=ap.round_number,
                is_active=True,
            )
        )

        if auction.current_auction_player_id == ap.id:
            auction.current_auction_player_id = None
            auction.current_highest_bid = None
            auction.current_highest_team_id = None
            auction.bidding_state = BiddingState.IDLE
            auction.bidding_deadline_at = None
            auction.paused_remaining_ms = None
        auction.version += 1

        await _record_audit(
            db,
            auction_id,
            actor.id,
            "ADMIN_OVERRIDE_SOLD",
            "AuctionPlayer",
            ap.id,
            reason=reason,
            before_state=before,
            after_state={"team_id": target_team.id, "price": price},
        )
        await _record_event(
            db,
            auction,
            "PLAYER_SOLD",
            {
                "auction_player_id": ap.id,
                "team_id": target_team.id,
                "team_name": target_team.name,
                "sold_price": price,
                "override": True,
                "reason": reason,
            },
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "PLAYER_SOLD", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def start_reauction_round(
    db: AsyncSession,
    auction_id: str,
    actor: User,
    category_id: Optional[str] = None,
    player_ids: Optional[List[str]] = None,
) -> AuctionSnapshotOut:
    """Create a new round containing eligible UNSOLD players while preserving all original round history."""
    async with acquire_auction_write_guard(db, auction_id):
        auction = await _get_auction_or_404(db, auction_id, lock=True)
        if auction.current_auction_player_id is not None:
            raise HTTPException(status_code=409, detail="Finalize the active player before starting a re-auction round")
        if auction.status == AuctionStatus.DRAFT:
            raise HTTPException(status_code=409, detail="Auction must be started first")

        # Find players currently unallocated who were UNSOLD in the latest round they appeared
        active_alloc_p_ids = set(
            (
                await db.execute(
                    select(PlayerAllocation.player_id).where(
                        PlayerAllocation.auction_id == auction_id,
                        PlayerAllocation.is_active == True,  # noqa: E712
                    )
                )
            ).scalars().all()
        )
        unsold_stmt = (
            select(AuctionPlayer)
            .where(
                AuctionPlayer.auction_id == auction_id,
                AuctionPlayer.round_number == auction.current_round,
                AuctionPlayer.status == AuctionPlayerStatus.UNSOLD,
            )
        )
        if category_id:
            unsold_stmt = unsold_stmt.where(AuctionPlayer.category_id == category_id)
        if player_ids:
            unsold_stmt = unsold_stmt.where(AuctionPlayer.player_id.in_(player_ids))

        unsold_aps = [
            ap for ap in (await db.execute(unsold_stmt)).scalars().all() if ap.player_id not in active_alloc_p_ids
        ]
        if not unsold_aps:
            raise HTTPException(status_code=400, detail="No eligible UNSOLD players available for re-auction")

        new_round = auction.current_round + 1
        auction.current_round = new_round
        auction.current_category_id = None
        auction.status = AuctionStatus.LIVE
        auction.version += 1

        cat_ids_needed = sorted({ap.category_id for ap in unsold_aps})
        cats = (
            await db.execute(
                select(PlayerCategory)
                .where(PlayerCategory.id.in_(cat_ids_needed))
                .order_by(PlayerCategory.display_order.asc())
            )
        ).scalars().all()
        for idx, cat in enumerate(cats, start=1):
            db.add(
                AuctionCategory(
                    auction_id=auction_id,
                    category_id=cat.id,
                    round_number=new_round,
                    activation_order=idx,
                    status=AuctionCategoryStatus.PENDING,
                )
            )
        for ap in unsold_aps:
            db.add(
                AuctionPlayer(
                    auction_id=auction_id,
                    player_id=ap.player_id,
                    category_id=ap.category_id,
                    round_number=new_round,
                    status=AuctionPlayerStatus.UPCOMING,
                )
            )

        await _record_audit(
            db,
            auction_id,
            actor.id,
            "REAUCTION_ROUND_CREATED",
            "Auction",
            auction_id,
            after_state={"round_number": new_round, "player_count": len(unsold_aps)},
        )
        await _record_event(
            db,
            auction,
            "AUCTION_RESUMED",
            {"reauction_round": new_round, "player_count": len(unsold_aps)},
            actor.id,
        )
        await db.commit()

    snapshot = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "AUCTION_RESUMED", snapshot.auction.version, {"snapshot": snapshot.model_dump(mode="json")}
    )
    return snapshot


async def sweep_expired_bidding(db: AsyncSession) -> List[str]:
    """
    Checks for any ACTIVE bidding whose authoritative deadline has elapsed, transitions it
    to EXPIRED atomically, and broadcasts BIDDING_EXPIRED.
    """
    now = utcnow()
    expired_ids_res = await db.execute(
        select(Auction.id).where(
            Auction.status == AuctionStatus.LIVE,
            Auction.bidding_state == BiddingState.ACTIVE,
            Auction.bidding_deadline_at != None,  # noqa: E711
            Auction.bidding_deadline_at <= now,
        )
    )
    candidate_ids = list(expired_ids_res.scalars().all())
    transitioned: List[str] = []

    for auction_id in candidate_ids:
        async with acquire_auction_write_guard(db, auction_id):
            stmt = select(Auction).where(Auction.id == auction_id)
            if is_postgres_session(db):
                stmt = stmt.with_for_update(skip_locked=True)
            auction = (await db.execute(stmt)).scalar_one_or_none()
            if not auction:
                continue
            deadline = ensure_utc(auction.bidding_deadline_at)
            if (
                auction.status != AuctionStatus.LIVE
                or auction.bidding_state != BiddingState.ACTIVE
                or not deadline
                or utcnow() < deadline
            ):
                await db.rollback()
                continue

            auction.bidding_state = BiddingState.EXPIRED
            auction.bidding_deadline_at = None
            auction.version += 1
            if auction.current_auction_player_id:
                ap = await db.get(AuctionPlayer, auction.current_auction_player_id)
                if ap and ap.status == AuctionPlayerStatus.LIVE:
                    ap.status = AuctionPlayerStatus.EXPIRED

            await _record_event(
                db,
                auction,
                "BIDDING_EXPIRED",
                {
                    "auction_player_id": auction.current_auction_player_id,
                    "expired_at": utcnow().isoformat(),
                },
                None,
            )
            await db.commit()
            transitioned.append(auction_id)

    for auction_id in transitioned:
        snapshot = await build_auction_snapshot(db, auction_id)
        await ws_manager.broadcast_event(
            auction_id,
            "BIDDING_EXPIRED",
            snapshot.auction.version,
            {"snapshot": snapshot.model_dump(mode="json")},
        )
    return transitioned
