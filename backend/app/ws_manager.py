import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import WebSocket


@dataclass
class ConnectedClient:
    connection_id: str
    websocket: WebSocket
    auction_id: str
    user_id: Optional[str] = None
    username: str = "Spectator"
    role: str = "SPECTATOR"
    team_id: Optional[str] = None
    mode: str = "ROOM"  # ROOM or BIG_SCREEN
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "connection_id": self.connection_id,
            "user_id": self.user_id,
            "username": self.username,
            "role": self.role,
            "team_id": self.team_id,
            "mode": self.mode,
            "connected_at": self.connected_at.isoformat(),
        }


class ConnectionManager:
    def __init__(self) -> None:
        self._rooms: Dict[str, Dict[str, ConnectedClient]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        auction_id: str,
        user_id: Optional[str],
        username: str,
        role: str,
        team_id: Optional[str] = None,
        mode: str = "ROOM",
    ) -> ConnectedClient:
        await websocket.accept()
        client = ConnectedClient(
            connection_id=str(uuid.uuid4()),
            websocket=websocket,
            auction_id=auction_id,
            user_id=user_id,
            username=username,
            role=role,
            team_id=team_id,
            mode=mode,
        )
        async with self._lock:
            room = self._rooms.setdefault(auction_id, {})
            room[client.connection_id] = client
        return client

    async def disconnect(self, client: ConnectedClient) -> None:
        async with self._lock:
            room = self._rooms.get(client.auction_id)
            if room and client.connection_id in room:
                del room[client.connection_id]
            if room is not None and len(room) == 0:
                self._rooms.pop(client.auction_id, None)

    def get_participants(self, auction_id: str) -> List[Dict[str, Any]]:
        room = self._rooms.get(auction_id, {})
        return [c.to_public_dict() for c in room.values()]

    async def close_room(self, auction_id: str, reason: str = "Auction deleted") -> None:
        async with self._lock:
            room = self._rooms.pop(auction_id, None)
        if not room:
            return
        for client in room.values():
            try:
                await client.websocket.close(code=1000, reason=reason)
            except Exception:
                pass

    async def send_personal(self, client: ConnectedClient, message: Dict[str, Any]) -> None:
        try:
            await client.websocket.send_json(message)
        except Exception:
            await self.disconnect(client)

    async def broadcast_event(
        self,
        auction_id: str,
        event_type: str,
        version: int,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        envelope = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "auction_id": auction_id,
            "version": version,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        await self._broadcast_raw(auction_id, envelope)
        return envelope

    async def broadcast_user_targeted_event(
        self,
        auction_id: str,
        user_id: str,
        event_type: str,
        version: int,
        payload: Dict[str, Any],
    ) -> None:
        envelope = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "auction_id": auction_id,
            "version": version,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        async with self._lock:
            clients = [
                c for c in self._rooms.get(auction_id, {}).values() if c.user_id == user_id
            ]
        for client in clients:
            await self.send_personal(client, envelope)

    async def _broadcast_raw(self, auction_id: str, message: Dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._rooms.get(auction_id, {}).values())
        if not clients:
            return
        dead: List[ConnectedClient] = []
        for client in clients:
            try:
                await client.websocket.send_json(message)
            except Exception:
                dead.append(client)
        for client in dead:
            await self.disconnect(client)


ws_manager = ConnectionManager()
