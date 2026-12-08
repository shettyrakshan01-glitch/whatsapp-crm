import asyncio
from collections import defaultdict
from typing import Any, Dict, Set

from fastapi import WebSocket


class RealtimeHub:
    """In-process WebSocket hub keyed by company_id -> user_id -> sockets."""

    def __init__(self) -> None:
        self._connections: Dict[str, Dict[str, Set[WebSocket]]] = defaultdict(
            lambda: defaultdict(set)
        )
        self._lock = asyncio.Lock()

    async def connect(self, company_id: str, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[company_id][user_id].add(websocket)

    async def disconnect(self, company_id: str, user_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            user_sockets = self._connections.get(company_id, {}).get(user_id)
            if user_sockets and websocket in user_sockets:
                user_sockets.remove(websocket)

    async def send_to_user(self, company_id: str, user_id: str, event: Dict[str, Any]) -> None:
        sockets = list(self._connections.get(company_id, {}).get(user_id, set()))
        for ws in sockets:
            try:
                await ws.send_json(event)
            except Exception:
                await self.disconnect(company_id, user_id, ws)

    async def broadcast_company(self, company_id: str, event: Dict[str, Any]) -> None:
        company_map = self._connections.get(company_id, {})
        for user_id, sockets in list(company_map.items()):
            for ws in list(sockets):
                try:
                    await ws.send_json(event)
                except Exception:
                    await self.disconnect(company_id, user_id, ws)


realtime_hub = RealtimeHub()
