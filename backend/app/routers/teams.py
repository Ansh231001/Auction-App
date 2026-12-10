from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.database import get_db
from app.models import Auction, AuctionStatus, Team, TeamMember, User, UserRole
from app.schemas import AssignCaptainRequest, TeamCreateRequest, TeamStateOut, TeamUpdateRequest
from app.security import require_admin
from app.services.auction_service import _record_audit, build_auction_snapshot
import uuid

router = APIRouter(prefix="/api", tags=["teams"])


@router.get("/auctions/{auction_id}/teams", response_model=List[TeamStateOut])
async def list_teams(auction_id: str, db: AsyncSession = Depends(get_db)):
    snap = await build_auction_snapshot(db, auction_id)
    return snap.teams


@router.post("/auctions/{auction_id}/teams", response_model=TeamStateOut, status_code=status.HTTP_201_CREATED)
async def create_team(
    auction_id: str,
    req: TeamCreateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Teams cannot be added after auction starts")

    purse = req.initial_purse if req.initial_purse is not None else auction.initial_purse
    squad_size = req.max_squad_size if req.max_squad_size is not None else auction.max_squad_size

    existing = (
        await db.execute(
            select(Team).where(Team.auction_id == auction_id, Team.name == req.name)
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Team name already exists in this auction")

    team = Team(
        auction_id=auction_id,
        name=req.name,
        short_name=req.short_name.upper(),
        color=req.color,
        logo_url=req.logo_url,
        initial_purse=purse,
        remaining_purse=purse,
        max_squad_size=squad_size,
    )
    db.add(team)
    await db.flush()
    await _record_audit(db, auction_id, actor.id, "TEAM_CREATED", "Team", team.id, after_state={"name": team.name})
    await db.commit()

    snap = await build_auction_snapshot(db, auction_id)
    for t in snap.teams:
        if t.id == team.id:
            return t
    raise HTTPException(status_code=500, detail="Created team missing from snapshot")


@router.patch("/auctions/{auction_id}/teams/{team_id}", response_model=TeamStateOut)
async def update_team(
    auction_id: str,
    team_id: str,
    req: TeamUpdateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    team = await db.get(Team, team_id)
    if not team or team.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Team not found")

    if auction.status != AuctionStatus.DRAFT and (req.initial_purse is not None or req.max_squad_size is not None):
        raise HTTPException(status_code=409, detail="Purse and squad size are locked once the auction starts")

    data = req.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k == "short_name" and v:
            v = v.upper()
        setattr(team, k, v)
        if k == "initial_purse" and auction.status == AuctionStatus.DRAFT:
            team.remaining_purse = v

    await _record_audit(db, auction_id, actor.id, "TEAM_UPDATED", "Team", team.id, after_state=data)
    await db.commit()

    snap = await build_auction_snapshot(db, auction_id)
    for t in snap.teams:
        if t.id == team.id:
            return t
    raise HTTPException(status_code=404, detail="Team not found")


@router.delete("/auctions/{auction_id}/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    auction_id: str,
    team_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Cannot delete teams after auction starts")
    team = await db.get(Team, team_id)
    if not team or team.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Team not found")
    await db.delete(team)
    await _record_audit(db, auction_id, actor.id, "TEAM_DELETED", "Team", team_id)
    await db.commit()


@router.post("/auctions/{auction_id}/teams/{team_id}/captain", response_model=TeamStateOut)
async def assign_captain(
    auction_id: str,
    team_id: str,
    req: AssignCaptainRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    team = await db.get(Team, team_id)
    if not team or team.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Team not found")
    user = await db.get(User, req.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role != UserRole.CAPTAIN:
        raise HTTPException(status_code=400, detail="Assigned user must have CAPTAIN role")

    # Remove previous captain assignment on this team and ensure captain isn't assigned to multiple teams in same auction
    await db.execute(delete(TeamMember).where(TeamMember.team_id == team_id))
    same_auction_team_ids = select(Team.id).where(Team.auction_id == auction_id)
    await db.execute(
        delete(TeamMember).where(TeamMember.user_id == user.id, TeamMember.team_id.in_(same_auction_team_ids))
    )

    db.add(TeamMember(team_id=team_id, user_id=user.id, role_in_team="CAPTAIN"))
    await _record_audit(
        db, auction_id, actor.id, "CAPTAIN_ASSIGNED", "Team", team_id, after_state={"captain_user_id": user.id}
    )
    await db.commit()

    snap = await build_auction_snapshot(db, auction_id)
    for t in snap.teams:
        if t.id == team_id:
            return t
    raise HTTPException(status_code=404, detail="Team not found")


@router.post("/auctions/{auction_id}/teams/{team_id}/logo")
async def upload_team_logo(
    auction_id: str,
    team_id: str,
    file: UploadFile = File(...),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    team = await db.get(Team, team_id)
    if not team or team.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Team not found")
    settings = get_settings()
    ext = (file.filename or "png").split(".")[-1].lower()
    if ext not in {"png", "jpg", "jpeg", "webp", "svg"}:
        raise HTTPException(status_code=400, detail="Unsupported image format")
    fname = f"team_{team_id}_{uuid.uuid4().hex[:8]}.{ext}"
    dest = settings.upload_path / fname
    content = await file.read()
    dest.write_bytes(content)
    team.logo_url = f"/uploads/{fname}"
    await db.commit()
    return {"logo_url": team.logo_url}
