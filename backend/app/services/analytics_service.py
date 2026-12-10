from typing import Any, Dict, List
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    Auction,
    AuctionPlayer,
    AuctionPlayerStatus,
    Player,
    PlayerAllocation,
    PlayerCategory,
    Team,
)


async def compute_auction_analytics(db: AsyncSession, auction_id: str) -> Dict[str, Any]:
    auction = await db.get(Auction, auction_id)
    if not auction:
        return {}

    cats = (
        await db.execute(
            select(PlayerCategory)
            .where(PlayerCategory.auction_id == auction_id)
            .order_by(PlayerCategory.display_order.asc())
        )
    ).scalars().all()
    cat_map = {c.id: c for c in cats}

    teams = (
        await db.execute(select(Team).where(Team.auction_id == auction_id).order_by(Team.name.asc()))
    ).scalars().all()
    team_map = {t.id: t for t in teams}

    players = (
        await db.execute(select(Player).where(Player.auction_id == auction_id).order_by(Player.player_code.asc()))
    ).scalars().all()
    player_map = {p.id: p for p in players}

    allocs = (
        await db.execute(
            select(PlayerAllocation).where(
                PlayerAllocation.auction_id == auction_id,
                PlayerAllocation.is_active == True,  # noqa: E712
            )
        )
    ).scalars().all()
    alloc_by_player = {a.player_id: a for a in allocs}

    aps = (
        await db.execute(
            select(AuctionPlayer)
            .where(AuctionPlayer.auction_id == auction_id)
            .order_by(AuctionPlayer.round_number.asc())
        )
    ).scalars().all()
    latest_ap_by_player: Dict[str, AuctionPlayer] = {}
    for ap in aps:
        latest_ap_by_player[ap.player_id] = ap

    sold_items = []
    unsold_count = 0
    upcoming_count = 0

    cat_spending: Dict[str, Dict[str, Any]] = {
        c.id: {
            "category_id": c.id,
            "category_name": c.name,
            "total_players": 0,
            "sold_count": 0,
            "unsold_count": 0,
            "total_spent": 0,
            "average_price": 0,
        }
        for c in cats
    }

    for p in players:
        c_stat = cat_spending.get(p.category_id)
        if c_stat:
            c_stat["total_players"] += 1

        alloc = alloc_by_player.get(p.id)
        if alloc:
            team = team_map.get(alloc.team_id)
            cat = cat_map.get(p.category_id)
            sold_items.append(
                {
                    "player_id": p.id,
                    "player_code": p.player_code,
                    "full_name": p.full_name,
                    "category_id": p.category_id,
                    "category_name": cat.name if cat else "Unknown",
                    "team_id": alloc.team_id,
                    "team_name": team.name if team else "Unknown",
                    "team_short_name": team.short_name if team else "???",
                    "purchase_price": alloc.purchase_price,
                    "round_number": alloc.round_number,
                }
            )
            if c_stat:
                c_stat["sold_count"] += 1
                c_stat["total_spent"] += alloc.purchase_price
        else:
            ap = latest_ap_by_player.get(p.id)
            if ap and ap.status == AuctionPlayerStatus.UNSOLD:
                unsold_count += 1
                if c_stat:
                    c_stat["unsold_count"] += 1
            else:
                upcoming_count += 1

    for c_stat in cat_spending.values():
        if c_stat["sold_count"] > 0:
            c_stat["average_price"] = round(c_stat["total_spent"] / c_stat["sold_count"], 2)

    total_spent = sum(item["purchase_price"] for item in sold_items)
    sold_count = len(sold_items)
    avg_price = round(total_spent / sold_count, 2) if sold_count > 0 else 0

    highest_priced = max(sold_items, key=lambda x: x["purchase_price"], default=None)
    cheapest_purchased = min(sold_items, key=lambda x: x["purchase_price"], default=None)

    team_breakdown: List[Dict[str, Any]] = []
    for t in teams:
        t_allocs = [a for a in allocs if a.team_id == t.id]
        t_spent = sum(a.purchase_price for a in t_allocs)
        cat_comp: Dict[str, int] = {c.name: 0 for c in cats}
        for a in t_allocs:
            p = player_map.get(a.player_id)
            if p and p.category_id in cat_map:
                cname = cat_map[p.category_id].name
                cat_comp[cname] = cat_comp.get(cname, 0) + 1
        team_breakdown.append(
            {
                "team_id": t.id,
                "team_name": t.name,
                "short_name": t.short_name,
                "color": t.color,
                "initial_purse": t.initial_purse,
                "remaining_purse": t.remaining_purse,
                "total_spent": t_spent,
                "players_bought": len(t_allocs),
                "max_squad_size": t.max_squad_size,
                "average_price": round(t_spent / len(t_allocs), 2) if t_allocs else 0,
                "category_composition": cat_comp,
            }
        )

    highest_spending_team = max(team_breakdown, key=lambda x: x["total_spent"], default=None)

    return {
        "auction_id": auction_id,
        "auction_name": auction.name,
        "status": auction.status.value,
        "total_players": len(players),
        "sold_count": sold_count,
        "unsold_count": unsold_count,
        "remaining_count": upcoming_count,
        "total_points_spent": total_spent,
        "average_purchase_price": avg_price,
        "highest_priced_player": highest_priced,
        "cheapest_purchased_player": cheapest_purchased,
        "highest_spending_team": highest_spending_team,
        "category_spending": list(cat_spending.values()),
        "team_breakdown": team_breakdown,
    }
