import pytest
from starlette.testclient import TestClient


def test_websocket_sync_reconnection_csv_import_override_and_exports(test_env):
    app = test_env["app"]
    auction_id = test_env["auction_id"]

    with TestClient(app) as sync_client:
        # Health check
        h = sync_client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["database"] == "connected"

        # Login as admin and captain1
        admin = sync_client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()
        cap1 = sync_client.post("/api/auth/login", json={"username": "captain1", "password": "captain123"}).json()
        ah = {"Authorization": f"Bearer {admin['access_token']}"}
        ch1 = {"Authorization": f"Bearer {cap1['access_token']}"}

        # Test CSV import on a newly created auction
        new_auc = sync_client.post(
            "/api/auctions",
            headers=ah,
            json={"name": "CSV Test Auction"},
        ).json()
        csv_content = (
            "full_name,category,base_price,batting_style,bowling_style,matches,runs\n"
            "Test Batter,Batsmen,100,Right-hand Bat,None,10,400\n"
            "Test Bowler,Bowlers,100,Left-hand Bat,Left-arm Fast,12,50\n"
        )
        imp = sync_client.post(
            f"/api/auctions/{new_auc['id']}/players/import-csv",
            headers=ah,
            files={"file": ("players.csv", csv_content.encode("utf-8"), "text/csv")},
        )
        assert imp.status_code == 200
        assert imp.json()["created_count"] == 2

        # Connect WebSocket as captain1 and spectator (unauthenticated), start auction, place bid, verify broadcast
        with sync_client.websocket_connect(f"/ws/auctions/{auction_id}?token={cap1['access_token']}") as ws_cap:
            init_msg = ws_cap.receive_json()
            assert init_msg["event_type"] == "STATE_SNAPSHOT"
            assert len(init_msg["payload"]["snapshot"]["all_players"]) == 28

            # Start auction & activate GOAT player (base price 1000)
            sync_client.post(f"/api/auctions/{auction_id}/start", headers=ah)
            snap = sync_client.get(f"/api/auctions/{auction_id}/snapshot").json()
            cat_id = snap["categories"][0]["id"]
            sync_client.post(f"/api/auctions/{auction_id}/categories/{cat_id}/activate", headers=ah)
            sync_client.post(f"/api/auctions/{auction_id}/players/next", headers=ah)
            sync_client.post(f"/api/auctions/{auction_id}/bidding/start", headers=ah)

            bid_res = sync_client.post(
                f"/api/auctions/{auction_id}/bids",
                headers=ch1,
                json={"team_id": cap1["user"]["assigned_team_id"], "amount": 1000, "idempotency_key": "ws-bid-1"},
            )
            assert bid_res.status_code == 200

            sold_snap = sync_client.post(f"/api/auctions/{auction_id}/finalize/sold", headers=ah).json()
            sold_ap = next(p for p in sold_snap["all_players"] if p["status"] == "SOLD")

            # Drain events and ensure BID_ACCEPTED & PLAYER_SOLD arrived
            seen_types = set()
            for _ in range(12):
                msg = ws_cap.receive_json()
                seen_types.add(msg["event_type"])
                if "PLAYER_SOLD" in seen_types:
                    break
            assert "BID_ACCEPTED" in seen_types
            assert "PLAYER_SOLD" in seen_types

        # Reconnect WebSocket without token (Spectator / Big Screen): gets complete updated state snapshot
        with sync_client.websocket_connect(f"/ws/auctions/{auction_id}?mode=BIG_SCREEN") as ws_screen:
            reconn_msg = ws_screen.receive_json()
            assert reconn_msg["event_type"] == "STATE_SNAPSHOT"
            teams = reconn_msg["payload"]["snapshot"]["teams"]
            c1_team = next(t for t in teams if t["id"] == cap1["user"]["assigned_team_id"])
            assert c1_team["remaining_purse"] == 9000
            assert c1_team["purchased_count"] == 1

            # Ping/Pong check
            ws_screen.send_json({"type": "PING"})
            while True:
                m = ws_screen.receive_json()
                if m["event_type"] == "PONG":
                    break

        # Admin Reopen workflow (refunds purse and allows re-finalization)
        reopen = sync_client.post(
            f"/api/auctions/{auction_id}/reopen",
            headers=ah,
            json={"auction_player_id": sold_ap["auction_player_id"], "reason": "Correction test"},
        )
        assert reopen.status_code == 200
        reopen_team = next(t for t in reopen.json()["teams"] if t["id"] == cap1["user"]["assigned_team_id"])
        assert reopen_team["remaining_purse"] == 10000
        assert reopen_team["purchased_count"] == 0

        # Admin Override Sold + Complete + Analytics + Exports (CSV & PDF)
        ov = sync_client.post(
            f"/api/auctions/{auction_id}/players/{sold_ap['auction_player_id']}/override",
            headers=ah,
            json={
                "team_id": cap1["user"]["assigned_team_id"],
                "price": 250,
                "reason": "Manual committee ruling",
            },
        )
        assert ov.status_code == 200

        comp = sync_client.post(f"/api/auctions/{auction_id}/complete", headers=ah, json={"reason": "Done"})
        assert comp.status_code == 200
        assert comp.json()["auction"]["status"] == "COMPLETED"

        analytics = sync_client.get(f"/api/auctions/{auction_id}/analytics")
        assert analytics.status_code == 200
        an_json = analytics.json()
        assert an_json["sold_count"] == 1
        assert an_json["total_points_spent"] == 250

        history = sync_client.get(f"/api/auctions/{auction_id}/history")
        assert history.status_code == 200
        assert len(history.json()["bids"]) >= 1

        audit = sync_client.get(f"/api/auctions/{auction_id}/audit-logs")
        assert audit.status_code == 200
        assert len(audit.json()) >= 2

        for rep in ("squads", "allocations", "expenditure", "history", "unsold"):
            csv_r = sync_client.get(f"/api/auctions/{auction_id}/export/{rep}.csv")
            assert csv_r.status_code == 200
            assert "text/csv" in csv_r.headers["content-type"]

            pdf_r = sync_client.get(f"/api/auctions/{auction_id}/export/{rep}.pdf")
            assert pdf_r.status_code == 200
            assert pdf_r.content.startswith(b"%PDF")
