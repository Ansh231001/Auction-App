from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import AuctionEvent, AuditLog, Bid, Player, PlayerCategory, Team, User
from app.services.analytics_service import compute_auction_analytics
from app.services.export_service import generate_csv_export, generate_pdf_export

router = APIRouter(prefix="/api", tags=["reports"])

VALID_REPORT_TYPES = {"squads", "allocations", "expenditure", "history", "unsold"}


@router.get("/auctions/{auction_id}/analytics")
async def get_analytics(auction_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    data = await compute_auction_analytics(db, auction_id)
    if not data:
        raise HTTPException(status_code=404, detail="Auction not found")
    return data


@router.get("/auctions/{auction_id}/history")
async def get_auction_history(auction_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    teams = {
        t.id: t
        for t in (await db.execute(select(Team).where(Team.auction_id == auction_id))).scalars().all()
    }
    players = {
        p.id: p
        for p in (await db.execute(select(Player).where(Player.auction_id == auction_id))).scalars().all()
    }
    cats = {
        c.id: c.name
        for c in (await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))).scalars().all()
    }

    from app.models import AuctionPlayer

    aps = {
        ap.id: ap
        for ap in (await db.execute(select(AuctionPlayer).where(AuctionPlayer.auction_id == auction_id))).scalars().all()
    }

    bids = (
        await db.execute(select(Bid).where(Bid.auction_id == auction_id).order_by(Bid.created_at.desc()))
    ).scalars().all()

    events = (
        await db.execute(
            select(AuctionEvent)
            .where(AuctionEvent.auction_id == auction_id)
            .order_by(AuctionEvent.auction_version.desc(), AuctionEvent.created_at.desc())
        )
    ).scalars().all()

    bid_rows = []
    for b in bids:
        ap = aps.get(b.auction_player_id)
        p = players.get(ap.player_id) if ap else None
        t = teams.get(b.team_id)
        bid_rows.append(
            {
                "id": b.id,
                "auction_player_id": b.auction_player_id,
                "player_name": p.full_name if p else "Unknown",
                "category_name": cats.get(p.category_id, "") if p else "",
                "team_id": b.team_id,
                "team_name": t.name if t else "Unknown",
                "team_short_name": t.short_name if t else "???",
                "team_color": t.color if t else "#64748B",
                "amount": b.amount,
                "round_number": b.round_number,
                "status": b.status.value,
                "rejection_reason": b.rejection_reason,
                "auction_version": b.auction_version,
                "created_at": b.created_at.isoformat(),
            }
        )

    event_rows = [
        {
            "id": e.id,
            "auction_version": e.auction_version,
            "event_type": e.event_type,
            "payload": e.payload_json,
            "actor_user_id": e.actor_user_id,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]

    return {"bids": bid_rows, "events": event_rows}


@router.get("/auctions/{auction_id}/audit-logs")
async def get_audit_logs(auction_id: str, db: AsyncSession = Depends(get_db)) -> List[Dict[str, Any]]:
    users = {u.id: u.username for u in (await db.execute(select(User))).scalars().all()}
    logs = (
        await db.execute(
            select(AuditLog).where(AuditLog.auction_id == auction_id).order_by(AuditLog.created_at.desc())
        )
    ).scalars().all()
    return [
        {
            "id": l.id,
            "actor_user_id": l.actor_user_id,
            "actor_username": users.get(l.actor_user_id, "System") if l.actor_user_id else "System",
            "action": l.action,
            "entity_type": l.entity_type,
            "entity_id": l.entity_id,
            "reason": l.reason,
            "before_state": l.before_state,
            "after_state": l.after_state,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/auctions/{auction_id}/export/{report_type}.csv")
async def export_csv(auction_id: str, report_type: str, db: AsyncSession = Depends(get_db)):
    if report_type not in VALID_REPORT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid report type. Must be one of {sorted(VALID_REPORT_TYPES)}")
    filename, content = await generate_csv_export(db, auction_id, report_type)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/auctions/{auction_id}/export/{report_type}.pdf")
async def export_pdf(auction_id: str, report_type: str, db: AsyncSession = Depends(get_db)):
    if report_type not in VALID_REPORT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid report type. Must be one of {sorted(VALID_REPORT_TYPES)}")
    filename, content = await generate_pdf_export(db, auction_id, report_type)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
