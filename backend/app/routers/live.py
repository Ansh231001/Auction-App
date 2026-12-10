from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import User
from app.schemas import (
    AdminReasonRequest,
    AuctionPlayerOut,
    AuctionSnapshotOut,
    OverrideSoldRequest,
    PlaceBidRequest,
    ReopenPlayerRequest,
    StartReauctionRequest,
)
from app.security import enforce_bid_rate_limit, require_admin, require_captain
from app.services.auction_service import (
    activate_category,
    activate_next_player_in_category,
    activate_player,
    close_bidding,
    finalize_sold,
    finalize_unsold,
    generate_or_get_category_sequence,
    override_player_sold,
    pause_bidding,
    place_bid,
    reopen_player,
    resume_bidding,
    start_bidding,
    start_reauction_round,
)

router = APIRouter(prefix="/api", tags=["live"])


@router.get("/auctions/{auction_id}/categories/{category_id}/sequence", response_model=List[AuctionPlayerOut])
async def get_or_preview_category_sequence(
    auction_id: str,
    category_id: str,
    regenerate: bool = Query(default=False),
    round_number: Optional[int] = Query(default=None),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await generate_or_get_category_sequence(
        db, auction_id, category_id, actor, regenerate=regenerate, round_number=round_number
    )


@router.post("/auctions/{auction_id}/categories/{category_id}/sequence", response_model=List[AuctionPlayerOut])
async def generate_category_sequence(
    auction_id: str,
    category_id: str,
    regenerate: bool = Query(default=False),
    round_number: Optional[int] = Query(default=None),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await generate_or_get_category_sequence(
        db, auction_id, category_id, actor, regenerate=regenerate, round_number=round_number
    )


@router.post("/auctions/{auction_id}/categories/{category_id}/activate", response_model=AuctionSnapshotOut)
async def api_activate_category(
    auction_id: str,
    category_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await activate_category(db, auction_id, category_id, actor)


@router.post("/auctions/{auction_id}/players/{auction_player_id}/activate", response_model=AuctionSnapshotOut)
async def api_activate_player(
    auction_id: str,
    auction_player_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await activate_player(db, auction_id, auction_player_id, actor)


@router.post("/auctions/{auction_id}/players/next", response_model=AuctionSnapshotOut)
async def api_activate_next_player(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await activate_next_player_in_category(db, auction_id, actor)


@router.post("/auctions/{auction_id}/bidding/start", response_model=AuctionSnapshotOut)
async def api_start_bidding(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await start_bidding(db, auction_id, actor)


@router.post("/auctions/{auction_id}/bidding/pause", response_model=AuctionSnapshotOut)
async def api_pause_bidding(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await pause_bidding(db, auction_id, actor)


@router.post("/auctions/{auction_id}/bidding/resume", response_model=AuctionSnapshotOut)
async def api_resume_bidding(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await resume_bidding(db, auction_id, actor)


@router.post("/auctions/{auction_id}/bidding/close", response_model=AuctionSnapshotOut)
async def api_close_bidding(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await close_bidding(db, auction_id, actor)


@router.post("/auctions/{auction_id}/bids", dependencies=[Depends(enforce_bid_rate_limit)])
async def api_place_bid(
    auction_id: str,
    req: PlaceBidRequest,
    actor: User = Depends(require_captain),
    db: AsyncSession = Depends(get_db),
):
    http_status, body = await place_bid(db, auction_id, actor, req)
    return JSONResponse(status_code=http_status, content=body)


@router.post("/auctions/{auction_id}/finalize/sold", response_model=AuctionSnapshotOut)
async def api_finalize_sold(
    auction_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await finalize_sold(db, auction_id, actor)


@router.post("/auctions/{auction_id}/finalize/unsold", response_model=AuctionSnapshotOut)
async def api_finalize_unsold(
    auction_id: str,
    req: AdminReasonRequest = AdminReasonRequest(),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await finalize_unsold(db, auction_id, actor, reason=req.reason)


@router.post("/auctions/{auction_id}/reopen", response_model=AuctionSnapshotOut)
async def api_reopen_player(
    auction_id: str,
    req: ReopenPlayerRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await reopen_player(db, auction_id, req.auction_player_id, req.reason, actor)


@router.post("/auctions/{auction_id}/players/{auction_player_id}/override", response_model=AuctionSnapshotOut)
async def api_override_sold(
    auction_id: str,
    auction_player_id: str,
    req: OverrideSoldRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await override_player_sold(
        db, auction_id, auction_player_id, req.team_id, req.price, req.reason, actor
    )


@router.post("/auctions/{auction_id}/reauction", response_model=AuctionSnapshotOut)
async def api_start_reauction(
    auction_id: str,
    req: StartReauctionRequest = StartReauctionRequest(),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await start_reauction_round(
        db, auction_id, actor, category_id=req.category_id, player_ids=req.player_ids
    )
