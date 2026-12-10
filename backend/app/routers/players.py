import csv
import io
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.database import get_db
from app.models import Auction, AuctionStatus, Player, PlayerCategory, User
from app.schemas import (
    AuctionPlayerOut,
    CategoryCreateRequest,
    CategoryOut,
    CategoryReorderRequest,
    CategoryUpdateRequest,
    PlayerCreateRequest,
    PlayerUpdateRequest,
)
from app.security import require_admin
from app.services.auction_service import _record_audit, build_auction_snapshot

router = APIRouter(prefix="/api", tags=["players"])


@router.get("/auctions/{auction_id}/categories", response_model=List[CategoryOut])
async def list_categories(auction_id: str, db: AsyncSession = Depends(get_db)):
    snap = await build_auction_snapshot(db, auction_id)
    return snap.categories


@router.post("/auctions/{auction_id}/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    auction_id: str,
    req: CategoryCreateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Categories cannot be added after auction starts")
    existing = (
        await db.execute(
            select(PlayerCategory).where(PlayerCategory.auction_id == auction_id, PlayerCategory.name == req.name)
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Category name already exists")
    cat = PlayerCategory(auction_id=auction_id, name=req.name, display_order=req.display_order)
    db.add(cat)
    await db.flush()
    await _record_audit(db, auction_id, actor.id, "CATEGORY_CREATED", "PlayerCategory", cat.id)
    await db.commit()
    return CategoryOut(id=cat.id, auction_id=cat.auction_id, name=cat.name, display_order=cat.display_order)


@router.patch("/auctions/{auction_id}/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    auction_id: str,
    category_id: str,
    req: CategoryUpdateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    cat = await db.get(PlayerCategory, category_id)
    if not cat or cat.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Category not found")
    data = req.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(cat, k, v)
    await _record_audit(db, auction_id, actor.id, "CATEGORY_UPDATED", "PlayerCategory", cat.id, after_state=data)
    await db.commit()
    return CategoryOut(id=cat.id, auction_id=cat.auction_id, name=cat.name, display_order=cat.display_order)


@router.post("/auctions/{auction_id}/categories/reorder", response_model=List[CategoryOut])
async def reorder_categories(
    auction_id: str,
    req: CategoryReorderRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Category order is locked once the auction starts")

    cats = (await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))).scalars().all()
    cat_map = {c.id: c for c in cats}
    for idx, cid in enumerate(req.category_ids, start=1):
        if cid in cat_map:
            cat_map[cid].display_order = idx
    await _record_audit(
        db, auction_id, actor.id, "CATEGORIES_REORDERED", "Auction", auction_id, after_state={"order": req.category_ids}
    )
    await db.commit()
    snap = await build_auction_snapshot(db, auction_id)
    return snap.categories


@router.delete("/auctions/{auction_id}/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    auction_id: str,
    category_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Cannot delete categories after auction starts")
    cat = await db.get(PlayerCategory, category_id)
    if not cat or cat.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Category not found")
    p_cnt = await db.scalar(select(func.count(Player.id)).where(Player.category_id == category_id))
    if (p_cnt or 0) > 0:
        raise HTTPException(status_code=409, detail="Reassign or remove players in this category before deleting it")
    await db.delete(cat)
    await _record_audit(db, auction_id, actor.id, "CATEGORY_DELETED", "PlayerCategory", category_id)
    await db.commit()


@router.get("/auctions/{auction_id}/players", response_model=List[AuctionPlayerOut])
async def list_players(
    auction_id: str,
    category_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    snap = await build_auction_snapshot(db, auction_id)
    if category_id:
        return [p for p in snap.all_players if p.category_id == category_id]
    return snap.all_players


@router.post("/auctions/{auction_id}/players", response_model=AuctionPlayerOut, status_code=status.HTTP_201_CREATED)
async def create_player(
    auction_id: str,
    req: PlayerCreateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Players cannot be added after auction starts")

    cat = await db.get(PlayerCategory, req.category_id)
    if not cat or cat.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Category not found")

    existing_cnt = await db.scalar(select(func.count(Player.id)).where(Player.auction_id == auction_id)) or 0
    code = req.player_code or f"PLR-{existing_cnt + 1:03d}"

    player = Player(
        auction_id=auction_id,
        category_id=cat.id,
        player_code=code,
        full_name=req.full_name,
        photo_url=req.photo_url,
        base_price=req.base_price if req.base_price is not None else auction.base_price,
        batting_style=req.batting_style,
        bowling_style=req.bowling_style,
        description=req.description,
        stats_json=req.stats_json,
    )
    db.add(player)
    await db.flush()
    await _record_audit(db, auction_id, actor.id, "PLAYER_CREATED", "Player", player.id, after_state={"name": player.full_name})
    await db.commit()

    return AuctionPlayerOut(
        auction_player_id=player.id,
        player_id=player.id,
        player_code=player.player_code,
        full_name=player.full_name,
        category_id=cat.id,
        category_name=cat.name,
        photo_url=player.photo_url,
        base_price=player.base_price,
        batting_style=player.batting_style,
        bowling_style=player.bowling_style,
        description=player.description,
        stats_json=player.stats_json,
        round_number=1,
        sequence_order=None,
        status="UPCOMING",
    )


@router.patch("/auctions/{auction_id}/players/{player_id}", response_model=AuctionPlayerOut)
async def update_player(
    auction_id: str,
    player_id: str,
    req: PlayerUpdateRequest,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Players cannot be edited after auction starts")

    player = await db.get(Player, player_id)
    if not player or player.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Player not found")

    data = req.model_dump(exclude_unset=True)
    if "category_id" in data:
        cat = await db.get(PlayerCategory, data["category_id"])
        if not cat or cat.auction_id != auction_id:
            raise HTTPException(status_code=404, detail="Target category not found")
    for k, v in data.items():
        setattr(player, k, v)

    await _record_audit(db, auction_id, actor.id, "PLAYER_UPDATED", "Player", player.id, after_state=data)
    await db.commit()
    cat = await db.get(PlayerCategory, player.category_id)
    return AuctionPlayerOut(
        auction_player_id=player.id,
        player_id=player.id,
        player_code=player.player_code,
        full_name=player.full_name,
        category_id=player.category_id,
        category_name=cat.name if cat else "",
        photo_url=player.photo_url,
        base_price=player.base_price,
        batting_style=player.batting_style,
        bowling_style=player.bowling_style,
        description=player.description,
        stats_json=player.stats_json or {},
        round_number=1,
        sequence_order=None,
        status="UPCOMING",
    )


@router.delete("/auctions/{auction_id}/players/{player_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_player(
    auction_id: str,
    player_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Players cannot be removed after auction starts")
    player = await db.get(Player, player_id)
    if not player or player.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Player not found")
    await db.delete(player)
    await _record_audit(db, auction_id, actor.id, "PLAYER_DELETED", "Player", player_id)
    await db.commit()


@router.post("/auctions/{auction_id}/players/{player_id}/photo")
async def upload_player_photo(
    auction_id: str,
    player_id: str,
    file: UploadFile = File(...),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    player = await db.get(Player, player_id)
    if not player or player.auction_id != auction_id:
        raise HTTPException(status_code=404, detail="Player not found")
    settings = get_settings()
    ext = (file.filename or "png").split(".")[-1].lower()
    if ext not in {"png", "jpg", "jpeg", "webp"}:
        raise HTTPException(status_code=400, detail="Unsupported image format")
    fname = f"player_{player_id}_{uuid.uuid4().hex[:8]}.{ext}"
    dest = settings.upload_path / fname
    dest.write_bytes(await file.read())
    player.photo_url = f"/uploads/{fname}"
    await db.commit()
    return {"photo_url": player.photo_url}


@router.post("/auctions/{auction_id}/players/import-csv")
async def import_players_csv(
    auction_id: str,
    file: UploadFile = File(...),
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    auction = await db.get(Auction, auction_id)
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(status_code=409, detail="CSV import is only allowed before the auction starts")

    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    cats = (await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))).scalars().all()
    cat_by_lower = {c.name.strip().lower(): c for c in cats}
    next_order = max([c.display_order for c in cats], default=0) + 1

    existing_cnt = await db.scalar(select(func.count(Player.id)).where(Player.auction_id == auction_id)) or 0
    created_count = 0
    skipped = []

    for idx, row in enumerate(reader, start=1):
        norm = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items() if k}
        full_name = norm.get("full_name") or norm.get("name") or norm.get("player_name")
        cat_name = norm.get("category") or "Batsmen"
        if not full_name:
            skipped.append({"row": idx, "reason": "Missing player name"})
            continue

        cat = cat_by_lower.get(cat_name.lower())
        if not cat:
            cat = PlayerCategory(auction_id=auction_id, name=cat_name, display_order=next_order)
            next_order += 1
            db.add(cat)
            await db.flush()
            cat_by_lower[cat_name.lower()] = cat

        existing_cnt += 1
        code = norm.get("player_code") or f"PLR-{existing_cnt:03d}"
        base_price_raw = norm.get("base_price")
        base_price = int(base_price_raw) if base_price_raw and base_price_raw.isdigit() else auction.base_price

        stats = {}
        for sk in ("matches", "runs", "wickets", "strike_rate", "economy", "average"):
            if norm.get(sk):
                stats[sk] = norm[sk]

        player = Player(
            auction_id=auction_id,
            category_id=cat.id,
            player_code=code,
            full_name=full_name,
            photo_url=norm.get("photo_url") or None,
            base_price=base_price,
            batting_style=norm.get("batting_style") or None,
            bowling_style=norm.get("bowling_style") or None,
            description=norm.get("description") or None,
            stats_json=stats,
        )
        db.add(player)
        created_count += 1

    await _record_audit(
        db,
        auction_id,
        actor.id,
        "PLAYERS_CSV_IMPORTED",
        "Auction",
        auction_id,
        after_state={"created_count": created_count, "skipped": skipped},
    )
    await db.commit()
    return {"created_count": created_count, "skipped": skipped}
