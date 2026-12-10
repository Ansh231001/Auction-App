import csv
import io
from typing import List, Tuple
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    Auction,
    AuctionEvent,
    AuctionPlayer,
    AuctionPlayerStatus,
    Bid,
    Player,
    PlayerAllocation,
    PlayerCategory,
    Team,
)
from app.services.analytics_service import compute_auction_analytics


async def _gather_report_rows(
    db: AsyncSession, auction_id: str, report_type: str
) -> Tuple[str, List[str], List[List[str]]]:
    auction = await db.get(Auction, auction_id)
    title_prefix = auction.name if auction else "Cricket Auction"

    cats = {
        c.id: c.name
        for c in (await db.execute(select(PlayerCategory).where(PlayerCategory.auction_id == auction_id))).scalars().all()
    }
    teams = {
        t.id: t
        for t in (await db.execute(select(Team).where(Team.auction_id == auction_id).order_by(Team.name.asc()))).scalars().all()
    }
    players = {
        p.id: p
        for p in (await db.execute(select(Player).where(Player.auction_id == auction_id))).scalars().all()
    }

    if report_type == "squads":
        allocs = (
            await db.execute(
                select(PlayerAllocation)
                .where(PlayerAllocation.auction_id == auction_id, PlayerAllocation.is_active == True)  # noqa: E712
                .order_by(PlayerAllocation.team_id.asc(), PlayerAllocation.purchase_price.desc())
            )
        ).scalars().all()
        headers = ["Team", "Short Name", "Player Code", "Player Name", "Category", "Round", "Purchase Price"]
        rows = []
        for a in allocs:
            t = teams.get(a.team_id)
            p = players.get(a.player_id)
            rows.append([
                t.name if t else "Unknown",
                t.short_name if t else "",
                p.player_code if p else "",
                p.full_name if p else "",
                cats.get(p.category_id, "") if p else "",
                str(a.round_number),
                str(a.purchase_price),
            ])
        return f"{title_prefix} - Final Team Squads", headers, rows

    if report_type == "allocations":
        allocs = (
            await db.execute(
                select(PlayerAllocation)
                .where(PlayerAllocation.auction_id == auction_id, PlayerAllocation.is_active == True)  # noqa: E712
                .order_by(PlayerAllocation.allocated_at.asc())
            )
        ).scalars().all()
        headers = ["Player Code", "Player Name", "Category", "Base Price", "Sold Price", "Winning Team", "Round", "Allocated At (UTC)"]
        rows = []
        for a in allocs:
            t = teams.get(a.team_id)
            p = players.get(a.player_id)
            rows.append([
                p.player_code if p else "",
                p.full_name if p else "",
                cats.get(p.category_id, "") if p else "",
                str(p.base_price if p else ""),
                str(a.purchase_price),
                t.name if t else "",
                str(a.round_number),
                a.allocated_at.isoformat(),
            ])
        return f"{title_prefix} - Player Allocation Report", headers, rows

    if report_type == "expenditure":
        analytics = await compute_auction_analytics(db, auction_id)
        headers = ["Team", "Short Name", "Initial Purse", "Total Spent", "Remaining Purse", "Players Bought", "Max Squad", "Avg Price"]
        rows = []
        for tb in analytics.get("team_breakdown", []):
            rows.append([
                tb["team_name"],
                tb["short_name"],
                str(tb["initial_purse"]),
                str(tb["total_spent"]),
                str(tb["remaining_purse"]),
                str(tb["players_bought"]),
                str(tb["max_squad_size"]),
                str(tb["average_price"]),
            ])
        return f"{title_prefix} - Team Expenditure Report", headers, rows

    if report_type == "unsold":
        active_alloc_pids = set(
            (
                await db.execute(
                    select(PlayerAllocation.player_id).where(
                        PlayerAllocation.auction_id == auction_id,
                        PlayerAllocation.is_active == True,  # noqa: E712
                    )
                )
            ).scalars().all()
        )
        aps = (
            await db.execute(
                select(AuctionPlayer)
                .where(
                    AuctionPlayer.auction_id == auction_id,
                    AuctionPlayer.status == AuctionPlayerStatus.UNSOLD,
                )
                .order_by(AuctionPlayer.round_number.asc())
            )
        ).scalars().all()
        seen = set()
        headers = ["Player Code", "Player Name", "Category", "Base Price", "Round", "Batting Style", "Bowling Style"]
        rows = []
        for ap in aps:
            if ap.player_id in active_alloc_pids or ap.player_id in seen:
                continue
            seen.add(ap.player_id)
            p = players.get(ap.player_id)
            if not p:
                continue
            rows.append([
                p.player_code,
                p.full_name,
                cats.get(p.category_id, ""),
                str(p.base_price),
                str(ap.round_number),
                p.batting_style or "-",
                p.bowling_style or "-",
            ])
        return f"{title_prefix} - Unsold Players Report", headers, rows

    if report_type == "history":
        bids = (
            await db.execute(
                select(Bid, AuctionPlayer.player_id)
                .join(AuctionPlayer, AuctionPlayer.id == Bid.auction_player_id)
                .where(Bid.auction_id == auction_id)
                .order_by(Bid.created_at.asc())
            )
        ).all()
        headers = ["Timestamp (UTC)", "Version", "Round", "Player", "Team", "Amount", "Status", "Reason"]
        rows = []
        for b, pid in bids:
            p = players.get(pid)
            t = teams.get(b.team_id)
            rows.append([
                b.created_at.isoformat(),
                str(b.auction_version),
                str(b.round_number),
                p.full_name if p else "",
                t.name if t else "",
                str(b.amount),
                b.status.value,
                b.rejection_reason or "",
            ])
        return f"{title_prefix} - Bidding & Auction History", headers, rows

    # Fallback: auction events
    events = (
        await db.execute(
            select(AuctionEvent)
            .where(AuctionEvent.auction_id == auction_id)
            .order_by(AuctionEvent.auction_version.asc(), AuctionEvent.created_at.asc())
        )
    ).scalars().all()
    headers = ["Timestamp (UTC)", "Version", "Event Type", "Details"]
    rows = [[e.created_at.isoformat(), str(e.auction_version), e.event_type, str(e.payload_json)] for e in events]
    return f"{title_prefix} - Event Log", headers, rows


async def generate_csv_export(db: AsyncSession, auction_id: str, report_type: str) -> Tuple[str, bytes]:
    _, headers, rows = await _gather_report_rows(db, auction_id, report_type)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    filename = f"auction_{report_type}.csv"
    return filename, buf.getvalue().encode("utf-8")


async def generate_pdf_export(db: AsyncSession, auction_id: str, report_type: str) -> Tuple[str, bytes]:
    title, headers, rows = await _gather_report_rows(db, auction_id, report_type)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(title, styles["Title"]),
        Spacer(1, 10),
    ]
    data = [headers] + (rows if rows else [["No records available"] + [""] * (len(headers) - 1)])
    table = Table(data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    filename = f"auction_{report_type}.pdf"
    return filename, buf.getvalue()
