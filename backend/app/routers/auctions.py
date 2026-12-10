from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import (
    Auction,
    AuctionStatus,
    PlayerCategory,
    Team,
    User,
)
from app.schemas import (
    AdminReasonRequest,
    AuctionConfigUpdateRequest,
    AuctionCreateRequest,
    AuctionOut,
    AuctionSnapshotOut,
)
from app.security import require_admin
from app.seed import populate_auction_sdcc_defaults
from app.services.auction_service import (
    _record_audit,
    _record_event,
    _serialize_auction,
    build_auction_snapshot,
    complete_auction,
    delete_auction,
    pause_auction,
    resume_auction,
    start_auction,
)
from app.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["auctions"])

DEFAULT_CATEGORIES = ["Batsmen", "Bowlers", "All-rounders", "Wicketkeepers"]


@router.get("/auctions", response_model=List[AuctionOut])
async def list_auctions(db: AsyncSession = Depends(get_db)):
    auctions = (await db.execute(select(Auction).order_by(Auction.created_at.desc()))).scalars().all()
    return [_serialize_auction(a) for a in auctions]


@router.post("/auctions", response_model=AuctionOut, status_code=status.HTTP_201_CREATED)
async def create_auction(
    req: AuctionCreateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = Auction(
        name=req.name,
        status=AuctionStatus.DRAFT,
        num_teams=req.num_teams,
        initial_purse=req.initial_purse,
        base_price=req.base_price,
        min_increment=req.min_increment,
        max_squad_size=req.max_squad_size,
        bidding_duration_sec=req.bidding_duration_sec,
        anti_sniping_enabled=req.anti_sniping_enabled,
        anti_sniping_threshold_sec=req.anti_sniping_threshold_sec,
        anti_sniping_reset_sec=req.anti_sniping_reset_sec,
        min_squad_reserve_enabled=req.min_squad_reserve_enabled,
        randomize_categories=req.randomize_categories,
    )
    db.add(auction)
    await db.flush()

    for idx, cname in enumerate(DEFAULT_CATEGORIES, start=1):
        db.add(PlayerCategory(auction_id=auction.id, name=cname, display_order=idx))

    await _record_event(db, auction, "AUCTION_CREATED", {"name": auction.name}, actor.id)
    await _record_audit(db, auction.id, actor.id, "AUCTION_CREATED", "Auction", auction.id, after_state={"name": auction.name})
    await db.commit()
    await db.refresh(auction)
    return _serialize_auction(auction)


@router.get("/auctions/{auction_id}", response_model=AuctionOut)
async def get_auction(auction_id: str, db: AsyncSession = Depends(get_db)):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    return _serialize_auction(auction)


@router.patch("/auctions/{auction_id}/config", response_model=AuctionOut)
async def update_auction_config(
    auction_id: str,
    req: AuctionConfigUpdateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")

    if auction.status != AuctionStatus.DRAFT and not req.override_reason:
        raise HTTPException(
            status_code=409,
            detail="Auction settings are locked after the auction starts. Provide override_reason for an admin override.",
        )

    before = _serialize_auction(auction).model_dump(mode="json")
    update_data = req.model_dump(exclude_unset=True, exclude={"override_reason"})
    for field_name, val in update_data.items():
        setattr(auction, field_name, val)

    # Keep DRAFT teams aligned when initial_purse or max_squad_size changes before start
    if auction.status == AuctionStatus.DRAFT:
        teams = (await db.execute(select(Team).where(Team.auction_id == auction_id))).scalars().all()
        for t in teams:
            if "initial_purse" in update_data:
                t.initial_purse = auction.initial_purse
                t.remaining_purse = auction.initial_purse
            if "max_squad_size" in update_data:
                t.max_squad_size = auction.max_squad_size

    auction.version += 1
    await _record_audit(
        db,
        auction_id,
        actor.id,
        "AUCTION_CONFIG_UPDATED",
        "Auction",
        auction_id,
        reason=req.override_reason,
        before_state=before,
        after_state=_serialize_auction(auction).model_dump(mode="json"),
    )
    await db.commit()
    await db.refresh(auction)

    if auction.status != AuctionStatus.DRAFT:
        snap = await build_auction_snapshot(db, auction_id)
        await ws_manager.broadcast_event(
            auction_id, "STATE_SNAPSHOT", snap.auction.version, {"snapshot": snap.model_dump(mode="json")}
        )
    return _serialize_auction(auction)


@router.get("/auctions/{auction_id}/snapshot", response_model=AuctionSnapshotOut)
async def get_auction_snapshot(auction_id: str, db: AsyncSession = Depends(get_db)):
    return await build_auction_snapshot(db, auction_id)


@router.post("/auctions/{auction_id}/start", response_model=AuctionSnapshotOut)
async def api_start_auction(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await start_auction(db, auction_id, actor)


@router.post("/auctions/{auction_id}/pause", response_model=AuctionSnapshotOut)
async def api_pause_auction(
    auction_id: str,
    req: AdminReasonRequest = AdminReasonRequest(),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await pause_auction(db, auction_id, actor, reason=req.reason)


@router.post("/auctions/{auction_id}/resume", response_model=AuctionSnapshotOut)
async def api_resume_auction(
    auction_id: str,
    req: AdminReasonRequest = AdminReasonRequest(),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await resume_auction(db, auction_id, actor, reason=req.reason)


@router.post("/auctions/{auction_id}/complete", response_model=AuctionSnapshotOut)
async def api_complete_auction(
    auction_id: str,
    req: AdminReasonRequest = AdminReasonRequest(),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await complete_auction(db, auction_id, actor, reason=req.reason)


@router.delete("/auctions/{auction_id}", status_code=status.HTTP_204_NO_CONTENT)
async def api_delete_auction(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await delete_auction(db, auction_id, actor)
    return None


@router.post("/auctions/{auction_id}/seed-sdcc", response_model=AuctionSnapshotOut)
async def api_seed_sdcc_roster(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Can only load SDCC roster while auction is in DRAFT")

    await populate_auction_sdcc_defaults(db, auction, replace_existing=True)
    auction.version += 1
    await _record_audit(
        db, auction.id, actor.id, "SDCC_ROSTER_LOADED", "Auction", auction.id, after_state={"teams": 4, "players": 28}
    )
    await db.commit()
    snap = await build_auction_snapshot(db, auction_id)
    await ws_manager.broadcast_event(
        auction_id, "STATE_SNAPSHOT", snap.auction.version, {"snapshot": snap.model_dump(mode="json")}
    )
    return snap
