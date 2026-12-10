import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from app.database import get_session_factory
from app.models import Team, TeamMember, User
from app.security import decode_access_token, validate_ws_origin
from app.services.auction_service import build_auction_snapshot
from app.ws_manager import ws_manager

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/auctions/{auction_id}")
async def auction_websocket(
    websocket: WebSocket,
    auction_id: str,
    token: Optional[str] = Query(default=None),
    mode: str = Query(default="ROOM"),
):
    if not validate_ws_origin(websocket):
        await websocket.close(code=4003, reason="Origin not allowed")
        return

    user_id: Optional[str] = None
    username = "Spectator"
    role = "SPECTATOR"
    team_id: Optional[str] = None

    factory = get_session_factory()
    if token:
        try:
            payload = decode_access_token(token)
            uid = payload.get("sub")
            async with factory() as db:
                user = (
                    await db.execute(select(User).where(User.id == uid, User.is_active == True))  # noqa: E712
                ).scalar_one_or_none()
                if not user:
                    await websocket.close(code=4001, reason="Invalid user")
                    return
                user_id = user.id
                username = user.full_name or user.username
                role = user.role.value
                tm = (
                    await db.execute(
                        select(TeamMember)
                        .join(Team, Team.id == TeamMember.team_id)
                        .where(TeamMember.user_id == user.id, Team.auction_id == auction_id)
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if tm:
                    team_id = tm.team_id
        except Exception:
            await websocket.close(code=4001, reason="Invalid or expired token")
            return

    client = await ws_manager.connect(
        websocket=websocket,
        auction_id=auction_id,
        user_id=user_id,
        username=username,
        role=role,
        team_id=team_id,
        mode=mode,
    )

    try:
        async with factory() as db:
            snapshot = await build_auction_snapshot(db, auction_id)

        await ws_manager.send_personal(
            client,
            {
                "event_id": str(uuid.uuid4()),
                "event_type": "STATE_SNAPSHOT",
                "auction_id": auction_id,
                "version": snapshot.auction.version,
                "server_time": datetime.now(timezone.utc).isoformat(),
                "payload": {"snapshot": snapshot.model_dump(mode="json")},
            },
        )
        await ws_manager.broadcast_event(
            auction_id,
            "PARTICIPANT_CONNECTED",
            snapshot.auction.version,
            {
                "participant": client.to_public_dict(),
                "participants": ws_manager.get_participants(auction_id),
            },
        )

        while True:
            raw = await websocket.receive_json()
            msg_type = raw.get("type") if isinstance(raw, dict) else None
            if msg_type == "PING":
                await ws_manager.send_personal(
                    client,
                    {
                        "event_id": str(uuid.uuid4()),
                        "event_type": "PONG",
                        "auction_id": auction_id,
                        "version": snapshot.auction.version,
                        "server_time": datetime.now(timezone.utc).isoformat(),
                        "payload": {},
                    },
                )
            elif msg_type == "REQUEST_SNAPSHOT":
                async with factory() as db:
                    fresh_snap = await build_auction_snapshot(db, auction_id)
                await ws_manager.send_personal(
                    client,
                    {
                        "event_id": str(uuid.uuid4()),
                        "event_type": "STATE_SNAPSHOT",
                        "auction_id": auction_id,
                        "version": fresh_snap.auction.version,
                        "server_time": datetime.now(timezone.utc).isoformat(),
                        "payload": {"snapshot": fresh_snap.model_dump(mode="json")},
                    },
                )
    except WebSocketDisconnect:
        await ws_manager.disconnect(client)
        await ws_manager.broadcast_event(
            auction_id,
            "PARTICIPANT_DISCONNECTED",
            snapshot.auction.version,
            {
                "participant": client.to_public_dict(),
                "participants": ws_manager.get_participants(auction_id),
            },
        )
    except Exception:
        await ws_manager.disconnect(client)
