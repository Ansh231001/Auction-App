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

    # Scenario 1: Normal sequential increment for GOAT category (1000 -> 1100)
    other_cap = next(c for c in [c1, c2, c3, c4] if c["user"]["assigned_team_id"] != winning_team_id)
    bid_1100 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(other_cap["access_token"]),
        json={"team_id": other_cap["user"]["assigned_team_id"], "amount": 1100, "expected_version": next_v, "idempotency_key": "seq-1100"},
    )
    assert bid_1100.status_code == 200
    assert bid_1100.json()["amount"] == 1100

    # Scenario 17: Out-of-order / stale version rejected
    stale_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(dup_captain["access_token"]),
        json={"team_id": winning_team_id, "amount": 1200, "expected_version": v, "idempotency_key": "stale-v"},
    )
    assert stale_bid.status_code == 409
    assert stale_bid.json()["error_code"] == "STALE_VERSION"

    # Scenario 14: Finalize SOLD and verify duplicate SOLD fails cleanly
    sold_res = await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)
    assert sold_res.status_code == 200
    sold_snap = sold_res.json()
    bought_team = next(t for t in sold_snap["teams"] if t["id"] == other_cap["user"]["assigned_team_id"])
    assert bought_team["remaining_purse"] == 8900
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
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1100, "idempotency_key": "exp-1100"},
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
    c3 = await login(client, "captain3", "captain123")
    c4 = await login(client, "captain4", "captain123")
    ah = auth_headers(admin["access_token"])

    # Configure max_squad_size = 3, initial_purse = 4000, base_price = 1000, min_increment = 100 for fast reserve/cap test
    # (Players in GOAT category have base_price = 1000 and increment = 100)
    cfg = await client.patch(
        f"/api/auctions/{auction_id}/config",
        headers=ah,
        json={"initial_purse": 4000, "max_squad_size": 3, "base_price": 1000, "min_increment": 100},
    )
    assert cfg.status_code == 200

    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][0]['id']}/activate", headers=ah)

    # GOAT 1: Team 1 buys for 2000 (4000 - 2000 = 2000 left, 2 slots remaining -> reserve after next buy = 1000 -> max allowed bid = 1000)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    bidders = [c1, c2]
    for step, amt in enumerate(range(1000, 2001, 100)):
        bidder = bidders[step % 2]
        r = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(bidder["access_token"]),
            json={"team_id": bidder["user"]["assigned_team_id"], "amount": amt, "idempotency_key": f"p1-{amt}"},
        )
        assert r.status_code == 200
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # GOAT 2: Team 1 already has a GOAT so cannot bid in GOAT; Team 2 buys at 1000
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    goat_abstain = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "p2-abstain"},
    )
    assert goat_abstain.status_code == 409
    assert goat_abstain.json()["error_code"] == "GOAT_ALREADY_ACQUIRED"
    await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "p2-1000"},
    )
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # GOAT 3 & 4: Team 3 and Team 4 each buy 1 GOAT at 1000 (note max_allowed=2000 < 3000 so GOAT 4 is not auto-assigned at 3000)
    for idx, cap in ((3, c3), (4, c4)):
        act = await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
        assert act.status_code == 200
        await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
        r = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(cap["access_token"]),
            json={"team_id": cap["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": f"p{idx}-1000"},
        )
        assert r.status_code == 200
        await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Switch to Players category (base price 200, increment 100): Team 1 CAN bid here!
    await client.post(f"/api/auctions/{auction_id}/categories/{snap['categories'][1]['id']}/activate", headers=ah)

    # Players 1: Bid up to 1000 (Team 2), Team 1 tries 1100 -> MUST BE REJECTED by minimum squad reserve!
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    p5_bidders = [c2, c3]
    for step, amt in enumerate(range(200, 1001, 100)):
        bidder = p5_bidders[step % 2]
        r = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(bidder["access_token"]),
            json={"team_id": bidder["user"]["assigned_team_id"], "amount": amt, "idempotency_key": f"p5-{amt}"},
        )
        assert r.status_code == 200
    reserve_reject = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1100, "idempotency_key": "p5-1100-res"},
    )
    assert reserve_reject.status_code == 409
    assert reserve_reject.json()["error_code"] == "MIN_SQUAD_RESERVE"
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Players 2 & 3: Team 1 buys 2 Players at 200 each (reaches squad size 3/3)
    for idx in (6, 7):
        await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
        await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
        r = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c1["access_token"]),
            json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": f"p{idx}-200"},
        )
        assert r.status_code == 200
        await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Players 4: Verify SQUAD_FULL for Team 1 and 100 increment for Team 2
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    cap_reject = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "p8-cap"},
    )
    assert cap_reject.status_code == 409
    assert cap_reject.json()["error_code"] == "SQUAD_FULL"
    p8_b1 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "p8-200"},
    )
    assert p8_b1.status_code == 200
    assert p8_b1.json()["snapshot"]["next_required_bid"] == 300
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Activate next Player with no bids and mark UNSOLD -> then run Re-Auction Round 2!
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


@pytest.mark.asyncio
async def test_goat_rules_100_increment_abstain_and_fourth_goat_auto_assign(test_env):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    admin = await login(client, "admin", "admin123")
    c1 = await login(client, "captain1", "captain123")
    c2 = await login(client, "captain2", "captain123")
    c3 = await login(client, "captain3", "captain123")
    c4 = await login(client, "captain4", "captain123")
    ah = auth_headers(admin["access_token"])

    await client.post(f"/api/auctions/{auction_id}/start", headers=ah)
    snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
    goat_cat, players_cat = snap["categories"][0], snap["categories"][1]
    await client.post(f"/api/auctions/{auction_id}/categories/{goat_cat['id']}/activate", headers=ah)

    # GOAT #1: 100 increment only (1000 -> 1100 -> 1200), sold to c1
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    r1 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "g1-1000"},
    )
    assert r1.status_code == 200
    assert r1.json()["snapshot"]["next_required_bid"] == 1100
    r2 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1100, "idempotency_key": "g1-1100"},
    )
    assert r2.status_code == 200
    assert r2.json()["snapshot"]["next_required_bid"] == 1200
    r3 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1200, "idempotency_key": "g1-1200"},
    )
    assert r3.status_code == 200
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # GOAT #2: c1 is abstained from GOAT bidding, c2 wins for 1000
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    abstain_c1 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "g2-c1-abstain"},
    )
    assert abstain_c1.status_code == 409
    assert abstain_c1.json()["error_code"] == "GOAT_ALREADY_ACQUIRED"
    g2_win = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "g2-1000"},
    )
    assert g2_win.status_code == 200
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # GOAT #3: c2 is also abstained, c3 wins for 1000
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    abstain_c2 = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c2["access_token"]),
        json={"team_id": c2["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "g3-c2-abstain"},
    )
    assert abstain_c2.status_code == 409
    assert abstain_c2.json()["error_code"] == "GOAT_ALREADY_ACQUIRED"
    g3_win = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c3["access_token"]),
        json={"team_id": c3["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "g3-1000"},
    )
    assert g3_win.status_code == 200
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # GOAT #4: automatically assigned to c4 (the only team without a GOAT) for 3000 pts
    fourth_res = await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    assert fourth_res.status_code == 200
    fourth_snap = fourth_res.json()
    assert fourth_snap["current_player"] is None
    assert fourth_snap["auction"]["current_auction_player_id"] is None
    assert fourth_snap["categories"][0]["status"] == "COMPLETED"

    c4_team = next(t for t in fourth_snap["teams"] if t["id"] == c4["user"]["assigned_team_id"])
    assert c4_team["remaining_purse"] == 7000
    assert c4_team["purchased_count"] == 1
    assert c4_team["category_counts"]["GOAT"] == 1
    assert c4_team["squad"][0]["purchase_price"] == 3000

    # Captain who already has a GOAT CAN bid in the normal Players category
    await client.post(f"/api/auctions/{auction_id}/categories/{players_cat['id']}/activate", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    normal_bid = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "norm-200"},
    )
    assert normal_bid.status_code == 200
    await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Have c1 buy 5 more Players (total = 1 GOAT + 6 Players = 7 purchased + 1 captain = 8 players total)
    for idx in range(5):
        await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
        await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
        b_res = await client.post(
            f"/api/auctions/{auction_id}/bids",
            headers=auth_headers(c1["access_token"]),
            json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": f"c1-fill-{idx}"},
        )
        assert b_res.status_code == 200
        await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)

    # Now c1 has completed its 8 players (7 bought + 1 captain) and cannot bid further
    await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
    await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)
    full_reject = await client.post(
        f"/api/auctions/{auction_id}/bids",
        headers=auth_headers(c1["access_token"]),
        json={"team_id": c1["user"]["assigned_team_id"], "amount": 200, "idempotency_key": "c1-over-8"},
    )
    assert full_reject.status_code == 409
    assert full_reject.json()["error_code"] == "SQUAD_FULL"
    assert "8 players" in full_reject.json()["detail"]
