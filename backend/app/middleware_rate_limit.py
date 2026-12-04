"""Limitation de débit : 30 requêtes/minute/IP sur les routes publiques Candidat (exigence 16.6)."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from typing import Callable

PUBLIC_CANDIDATE_PREFIX = "/api/entretien/"


class RateLimitMiddleware:
    """Middleware ASGI à fenêtre glissante, en mémoire (un seul process)."""

    def __init__(
        self,
        app,
        limit: int = 30,
        window_s: float = 60.0,
        prefix: str = PUBLIC_CANDIDATE_PREFIX,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.limit = limit
        self.window_s = window_s
        self.prefix = prefix
        self.clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        ip = client[0] if client else "inconnue"
        now = self.clock()
        hits = self._hits[ip]
        while hits and now - hits[0] >= self.window_s:
            hits.popleft()
        if len(hits) >= self.limit:
            retry = max(1, int(self.window_s - (now - hits[0])))
            body = json.dumps({"detail": "Trop de requêtes, réessayez plus tard."}).encode()
            await send({
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"retry-after", str(retry).encode()),
                    (b"content-length", str(len(body)).encode()),
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return
        hits.append(now)
        await self.app(scope, receive, send)
