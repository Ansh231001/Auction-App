import asyncio
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import func, select, update
from app.models import Auction, AuctionPlayer, Bid, BidStatus, PlayerAllocation
from app.services.auction_service import sweep_expired_bidding


async def login(client, username: str, password: str):
    res = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def auth_headers(token: str):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_all_30_players_and_randomized_category_sequence_persistence(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    admin = await login(client, "admin", "admin123")
    ah = auth_headers(admin["access_token"])

    # Start auction
    res = await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    assert res.status_code == 200
    snap = res.json()
    assert len(snap["all_players"]) == 28
    assert len(snap["categories"]) == 2
    assert snap["categories"][0]["name"] == "GOAT"
    assert snap["categories"][1]["name"] == "Players"
    assert len(snap["teams"]) == 4

    # Attempting to activate Players before GOAT must fail (GOAT must open first)
    skip_goat = await client.post(
        f"/api/auctions/{auction_id}/categories/{snap['categories'][1]['id']}/activate", headers=ah
    )
    assert skip_goat.status_code == 409

    # Preview and activate each category; verify every player appears exactly once and sequence persists
    seen_player_ids = set()
    persisted_orders = {}
    for cat in snap["categories"]:
        seq_res = await client.post(
            f"/api/auctions/{auction_id}/categories/{cat['id']}/sequence", headers=ah
        )
        assert seq_res.status_code == 200
        seq = seq_res.json()
        assert len(seq) == cat["player_count"]
        orders = [p["sequence_order"] for p in seq]
        assert orders == list(range(1, len(seq) + 1))

        # Activate category (locks sequence)
        act_res = await client.post(
            f"/api/auctions/{auction_id}/categories/{cat['id']}/activate", headers=ah
        )
        assert act_res.status_code == 200

        # Trying to regenerate after lock must fail (409)
        regen_res = await client.post(
            f"/api/auctions/{auction_id}/categories/{cat['id']}/sequence?regenerate=true",
            headers=ah,
        )
        assert regen_res.status_code == 409

        # Re-fetching sequence returns exact same persisted order
        refetch_res = await client.get(
            f"/api/auctions/{auction_id}/categories/{cat['id']}/sequence", headers=ah
        )
        assert [p["player_id"] for p in refetch_res.json()] == [p["player_id"] for p in seq]
        persisted_orders[cat["id"]] = [p["player_id"] for p in seq]
        for p in seq:
            assert p["player_id"] not in seen_player_ids
            seen_player_ids.add(p["player_id"])

    assert len(seen_player_ids) == 28


@pytest.mark.asyncio
async def test_sequential_bidding_simultaneous_race_idempotency_and_duplicate_sold(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    admin = await login(client, "admin", "admin123")
    c1 = await login(client, "captain1", "captain123")
    c2 = await login(client, "captain2", "captain123")
    c3 = await login(client, "captain3", "captain123")
    c4 = await login(client, "captain4", "captain123")
    spec = await login(client, "spectator", "spectator123")

    ah = auth_headers(admin["access_token"])
    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)

    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    goat_cat = snap["categories"][0]
    assert goat_cat["name"] == "GOAT"
    await client.post(f"/api/auctions/{auction_id}/categories/{goat_cat['id']}/activate", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    start_res = await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    assert start_res.status_code == 200
    v = start_res.json()["auction"]["version"]

    # Unauthorized bidding checks (unauthenticated + spectator + wrong team)
    unauth_anon = await client.post(
        f"/api/auctions/{auction_id}/bids",
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "anon-1"},
    )
    assert unauth_anon.status_code == 401

    unauth_spec = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(spec["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "spec-1"},
    )
    assert unauth_spec.status_code == 403

    wrong_team = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "wrong-team"},
    )
    assert wrong_team.status_code == 403

    # Scenario 2 & 3: Simultaneous bids from all 4 captains for opening 1000 (GOAT start price)
    results = await asyncio.gather(
        client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c1["access_token"]),
            json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "expected_version": v, "idempotency_key": "race-1"},
        ),
        client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c2["access_token"]),
            json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "expected_version": v, "idempotency_key": "race-2"},
        ),
        client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c3["access_token"]),
            json={"team_id": c3["user"]["assigned_team_id"], "amount": 1000, "expected_version": v, "idempotency_key": "race-3"},
        ),
        client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c4["access_token"]),
            json={"team_id": c4["user"]["assigned_team_id"], "amount": 1000, "expected_version": v, "idempotency_key": "race-4"},
        ),
    )
    accepted_res = [r for r in results if r.status_code == 200]
    rejected_res = [r for r in results if r.status_code == 409]
    assert len(accepted_res) == 1
    assert len(rejected_res) == 3

    winner_info = accepted_res[0].json()
    winning_team_id = winner_info["team_id"]
    next_v = winner_info["auction_version"]

    # Scenario 6 & 18: Duplicate bid request (same idempotency key, e.g., multiple tabs / retry)
    dup_captain = next(c for c in [c1, c2, c3, c4] if c["user"]["assigned_team_id"] == winning_team_id)
    dup_key = next(
        f"race-{i}" for i, c in enumerate([c1, c2, c3, c4], start=1) if c["user"]["assigned_team_id"] == winning_team_id
    )
    dup_res = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(dup_captain["access_token"]),
        json={"team_id": winning_team_id, "amount": 1000, "expected_version": v, "idempotency_key": dup_key},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["bid_id"] == winner_info["bid_id"]

    # Scenario 1: Normal sequential increment for GOAT category (1000 -> 1500)
    other_cap = next(c for c in [c1, c2, c3, c4] if c["user"]["assigned_team_id"] != winning_team_id)
    bid_1500 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(other_cap["access_token"]),
        json={"team_id": other_cap["user"]["assigned_team_id"], "amount": 1500, "expected_version": next_v, "idempotency_key": "seq-1500"},
    )
    assert bid_1500.status_code == 200
    assert bid_1500.json()["amount"] == 1500

    # Scenario 17: Out-of-order / stale version rejected
    stale_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(dup_captain["access_token"]),
        json={"team_id": winning_team_id, "amount": 2000, "expected_version": v, "idempotency_key": "stale-v"},
    )
    assert stale_bid.status_code == 409
    assert stale_bid.json()["error_code"] == "STALE_VERSION"

    # Scenario 14: Finalize SOLD and verify duplicate SOLD fails cleanly
    sold_res = await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)
    assert sold_res.status_code == 200
    sold_snap = sold_res.json()
    bought_team = next(t for t in sold_snap["teams"] if t["id"] == other_cap["user"]["assigned_team_id"])
    assert bought_team["remaining_purse"] == 8500
    assert bought_team["purchased_count"] == 1

    dup_sold_res = await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)
    assert dup_sold_res.status_code == 409


@pytest.mark.asyncio
async def test_timer_anti_sniping_expiry_pause_resume_and_server_restart(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    factory = test_env["factory"]
    admin = await login(client, "admin", "admin123")
    c1 = await login(client, "captain1", "captain123")
    c2 = await login(client, "captain2", "captain123")
    ah = auth_headers(admin["access_token"])

    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][0]['id']}/activate", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)

    # Scenario 10: Pause & Resume auction rejects bids while paused
    pause_res = await client.post(f"/api/auctions/{auction_id}/pause", headers=ah, json={"reason": "Break"})
    assert pause_res.status_code == 200
    assert pause_res.json()["auction"]["status"] == "PAUSED"

    paused_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "paused-1"},
    )
    assert paused_bid.status_code == 409

    resume_res = await client.post(f"/api/auctions/{auction_id}/resume", headers=ah, json={"reason": "Back"})
    assert resume_res.status_code == 200
    assert resume_res.json()["auction"]["bidding_state"] == "ACTIVE"

    # Scenario 4: Anti-sniping reset within final 5 seconds
    async with factory() as db:
        near_deadline = datetime.now(timezone.utc) + timedelta(seconds=3)
        await db.execute(
            update(Auction).where(Auction.id == auction_id).values(bidding_deadline_at=near_deadline)
        )
        await db.commit()

    snipe_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "snipe-1000"},
    )
    assert snipe_bid.status_code == 200
    new_deadline = datetime.fromisoformat(snipe_bid.json()["bidding_deadline_at"])
    remaining = (new_deadline - datetime.now(timezone.utc)).total_seconds()
    assert remaining >= 13.0  # reset to full 15s!

    # Scenario 5: Bid after timer expiry is rejected & sweeper marks EXPIRED
    async with factory() as db:
        past_deadline = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.execute(
            update(Auction).where(Auction.id == auction_id).values(bidding_deadline_at=past_deadline)
        )
        await db.commit()

    expired_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1500, "idempotency_key": "exp-1500"},
    )
    assert expired_bid.status_code == 409
    assert expired_bid.json()["error_code"] in ("BIDDING_EXPIRED", "BIDDING_NOT_ACTIVE")

    # Scenario 13: Simulated server restart against persistent DB preserves sequence, bids, and state
    from app.main import create_app
    from httpx import ASGITransport, AsyncClient

    restarted_app = create_app()
    async with AsyncClient(transport=ASGITransport(app=restarted_app), base_url="http://testserver") as c_new:
        snap_after = (await c_new.get(f"/api/auctions/{auction_id}/snapshot")).json()
        assert snap_after["auction"]["current_highest_bid"] == 1000
        assert snap_after["auction"]["current_highest_team_id"] == c1["user"]["assigned_team_id"]
        assert len(snap_after["current_category_sequence"]) > 0


@pytest.mark.asyncio
async def test_purse_reserve_squad_capacity_unsold_reauction_and_invariants(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    factory = test_env["factory"]
    admin = await login(client, "admin", "admin123")
    c1 = await login(client, "captain1", "captain123")
    c2 = await login(client, "captain2", "captain123")
    ah = auth_headers(admin["access_token"])

    # Configure max_squad_size = 3, initial_purse = 4000, base_price = 1000, min_increment = 100 for fast reserve/cap test
    # (Players in GOAT category have base_price = 1000 and increment = 500)
    cfg = await client.patch(
        f"/api/auctions/{auction_id}/config",
        headers=ah,
        json={"initial_purse": 4000, "max_squad_size": 3, "base_price": 1000, "min_increment": 100},
    )
    assert cfg.status_code == 200

    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][0]['id']}/activate", headers=ah)

    # Player 1: Team 1 buys for 2000 (4000 - 2000 = 2000 left, 2 slots remaining -> reserve after next buy = 1000 -> max allowed bid = 1000)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "p1-1000"},
    )
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1500, "idempotency_key": "p1-1500"},
    )
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 2000, "idempotency_key": "p1-2000"},
    )
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Player 2: Team 2 bids 1000, Team 1 tries 1500 -> MUST BE REJECTED by minimum squad reserve!
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "p2-1000"},
    )
    reserve_reject = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1500, "idempotency_key": "p2-1500-res"},
    )
    assert reserve_reject.status_code == 409
    assert reserve_reject.json()["error_code"] == "MIN_SQUAD_RESERVE"
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Player 3 & 4: Team 1 buys 2 more at 1000 each (reaches squad size 3/3)
    for idx in (3, 4):
        await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
        await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
        r = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c1["access_token"]),
            json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": f"p{idx}-1000"},
        )
        assert r.status_code == 200
        await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Switch to Players category (base price 200, increment 100) and verify 100 increment + SQUAD_FULL
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][1]['id']}/activate", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    cap_reject = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "p5-cap"},
    )
    assert cap_reject.status_code == 409
    assert cap_reject.json()["error_code"] == "SQUAD_FULL"
    p5_b1 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "p5-200"},
    )
    assert p5_b1.status_code == 200
    assert p5_b1.json()["snapshot"]["next_required_bid"] == 300
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Activate Player 6 with no bids and mark UNSOLD -> then run Re-Auction Round 2!
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    unsold_res = await client.post(f"/api/auctions/{auction_id}/finalize/unsold", headers=ah, json={})
    assert unsold_res.status_code == 200

    reauction_res = await client.post(f"/api/auctions/{auction_id}/reauction", headers=ah, json={})
    assert reauction_res.status_code == 200
    r2_snap = reauction_res.json()
    assert r2_snap["auction"]["current_round"] == 2
    assert len(r2_snap["all_players"]) == 1

    # Verify DB invariants
    async with factory() as db:
        active_allocs = (
            await db.execute(
                select(PlayerAllocation).where(
                    PlayerAllocation.auction_id == auction_id,
                    PlayerAllocation.is_active == True,  # noqa: E712
                )
            )
        ).scalars().all()
        allocated_pids = [a.player_id for a in active_allocs]
        assert len(allocated_pids) == len(set(allocated_pids))  # No player allocated to 2 teams!
        # No team exceeds purse or max_squad_size
        for t in r2_snap["teams"]:
            assert t["remaining_purse"] >= 0
            assert t["purchased_count"] <= t["max_squad_size"]
