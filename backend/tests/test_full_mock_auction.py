import pytest
from sqlalchemy import select
from app.models import PlayerAllocation


async def _login(client, username: str, password: str):
    r = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()


@pytest.mark.asyncio
async def test_full_28_player_mock_auction_and_db_failure_health(test_env, monkeypatch):
    client = test_env["client"]
    auction_id = test_env["auction_id"]
    factory = test_env["factory"]

    admin = await _login(client, "admin", "admin123")
    captains = [
        await _login(client, "captain1", "captain123"),
        await _login(client, "captain2", "captain123"),
        await _login(client, "captain3", "captain123"),
        await _login(client, "captain4", "captain123"),
    ]
    ah = {"Authorization": f"Bearer {admin['access_token']}"}

    start_snap = (await client.post(f"/api/auctions/{auction_id}/start", headers=ah)).json()
    categories = start_snap["categories"]
    assert len(categories) == 2
    assert categories[0]["name"] == "GOAT"
    assert categories[1]["name"] == "Players"
    assert [t["name"] for t in start_snap["teams"]] == [
        "Team Kanav",
        "Team Gorish",
        "Team Avish",
        "Team Chirag",
    ]
    assert [t["captain_name"] for t in start_snap["teams"]] == [
        "Kanav Bajaj",
        "Gorish Mediratta",
        "Avish Khera",
        "Chirag Verma",
    ]

    cap_idx = 0
    sold_total = 0
    unsold_total = 0

    for cat in categories:
        await client.post(f"/api/auctions/{auction_id}/categories/{cat['id']}/activate", headers=ah)
        for p_idx in range(cat["player_count"]):
            act = await client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
            assert act.status_code == 200
            act_snap = act.json()
            if act_snap["current_player"] is None:
                # 4th GOAT is auto-assigned to the remaining team without a GOAT for 3000 pts
                assert cat["name"] == "GOAT"
                assert p_idx == 3
                sold_total += 1
                continue

            await client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)

            snap = (await client.get(f"/api/auctions/{auction_id}/snapshot")).json()
            base_bid = snap["current_player"]["base_price"]
            if cat["name"] == "GOAT":
                assert base_bid == 1000
            else:
                assert base_bid == 200

            # Rotate through captains who still have squad slots (< 7 auctioned + 1 captain = 8)
            placed = False
            for offset in range(4):
                c = captains[(cap_idx + offset) % 4]
                tid = c["user"]["assigned_team_id"]
                team_state = next(t for t in snap["teams"] if t["id"] == tid)
                if cat["name"] == "GOAT" and team_state["category_counts"].get("GOAT", 0) >= 1:
                    continue
                if team_state["available_slots"] > 0 and team_state["max_allowed_bid"] >= base_bid:
                    bid_r = await client.post(
                        f"/api/auctions/{auction_id}/bids",
                        headers={"Authorization": f"Bearer {c['access_token']}"},
                        json={
                            "team_id": tid,
                            "amount": base_bid,
                            "expected_version": snap["auction"]["version"],
                            "idempotency_key": f"mock-{cat['id']}-{p_idx}",
                        },
                    )
                    assert bid_r.status_code == 200
                    placed = True
                    cap_idx = (cap_idx + offset + 1) % 4
                    break

            if placed:
                fin = await client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah)
                assert fin.status_code == 200
                sold_total += 1
            else:
                fin = await client.post(f"/api/auctions/{auction_id}/finalize/unsold", headers=ah, json={})
                assert fin.status_code == 200
                unsold_total += 1

    # 4 teams * 7 max_squad_size = 28 sold (3 GOAT at 1000 + 1 auto-assigned GOAT at 3000 + 24 Players at 200 = 10800 total)
    assert sold_total == 28
    assert unsold_total == 0

    comp = await client.post(f"/api/auctions/{auction_id}/complete", headers=ah, json={"reason": "Tournament complete"})
    assert comp.status_code == 200
    final_snap = comp.json()
    assert final_snap["auction"]["status"] == "COMPLETED"

    purses = sorted(t["remaining_purse"] for t in final_snap["teams"])
    assert purses == [5800, 7800, 7800, 7800]
    for t in final_snap["teams"]:
        assert t["purchased_count"] == 7
        assert t["available_slots"] == 0
        assert t["category_counts"]["GOAT"] == 1

    analytics = (await client.get(f"/api/auctions/{auction_id}/analytics")).json()
    assert analytics["total_players"] == 28
    assert analytics["sold_count"] == 28
    assert analytics["unsold_count"] == 0
    assert analytics["total_points_spent"] == 10800

    async with factory() as db:
        allocs = (
            await db.execute(
                select(PlayerAllocation).where(
                    PlayerAllocation.auction_id == auction_id,
                    PlayerAllocation.is_active == True,  # noqa: E712
                )
            )
        ).scalars().all()
        assert len(allocs) == 28
        assert len({a.player_id for a in allocs}) == 28

    # Database failure health check returns 503
    import app.main as main_mod

    async def _broken_db():
        return False

    monkeypatch.setattr(main_mod, "check_db_health", _broken_db)
    h_down = await client.get("/api/health")
    assert h_down.status_code == 503
    assert h_down.json()["database"] == "unavailable"
