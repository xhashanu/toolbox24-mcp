"""Stateless Streamable HTTP transport with CORS, IP rate limiting, and :memory: SQLite."""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Receive, Scope, Send

from toolbox24_mcp import __version__
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server
from toolbox24_mcp.transports.a2a import make_a2a_handlers

_DEFAULT_RATE_LIMIT_REQUESTS = int(os.environ.get("TOOLBOX24_RATE_LIMIT_REQUESTS", "120"))
_DEFAULT_RATE_LIMIT_WINDOW = float(os.environ.get("TOOLBOX24_RATE_LIMIT_WINDOW", "60"))
_MAX_TRACKED_IPS = 4096


def _extract_client_ip(scope: Scope) -> str:
    """Resolve client IP respecting Cloudflare and reverse-proxy forwarding headers."""
    headers: dict[bytes, bytes] = {}
    for raw_k, raw_v in scope.get("headers", ()):
        headers[raw_k.lower()] = raw_v

    cf_ip = headers.get(b"cf-connecting-ip")
    if cf_ip:
        val = cf_ip.decode("latin-1", errors="ignore").strip()
        if val:
            return val

    xff = headers.get(b"x-forwarded-for")
    if xff:
        first = xff.decode("latin-1", errors="ignore").split(",")[0].strip()
        if first:
            return first

    client = scope.get("client")
    if client and len(client) >= 1 and client[0]:
        return str(client[0])
    return "unknown"


class IPRateLimitMiddleware:
    """Bounded sliding-window IP rate-limiting ASGI middleware."""

    def __init__(
        self,
        app: ASGIApp,
        max_requests: int = _DEFAULT_RATE_LIMIT_REQUESTS,
        window_seconds: float = _DEFAULT_RATE_LIMIT_WINDOW,
    ) -> None:
        self.app = app
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _is_allowed(self, client_ip: str, now: float) -> tuple[bool, int]:
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._buckets) >= _MAX_TRACKED_IPS:
                stale = [
                    ip
                    for ip, dq in self._buckets.items()
                    if not dq or dq[-1] <= cutoff
                ]
                for ip in stale:
                    del self._buckets[ip]
                while len(self._buckets) >= _MAX_TRACKED_IPS:
                    oldest_ip = next(iter(self._buckets))
                    del self._buckets[oldest_ip]

            dq = self._buckets.get(client_ip)
            if dq is None:
                dq = deque()
                self._buckets[client_ip] = dq

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= self.max_requests:
                retry_after = max(1, int(dq[0] + self.window_seconds - now) + 1)
                return False, retry_after

            dq.append(now)
            return True, 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        if path == "/health" or method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        client_ip = _extract_client_ip(scope)
        allowed, retry_after = self._is_allowed(client_ip, time.monotonic())
        if not allowed:
            body = json.dumps(
                {
                    "error": "rate_limit_exceeded",
                    "detail": "Too many requests from this client IP.",
                    "retry_after": retry_after,
                }
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"retry-after", str(retry_after).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


def create_http_app(
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    rate_limit_requests: int = _DEFAULT_RATE_LIMIT_REQUESTS,
    rate_limit_window_seconds: float = _DEFAULT_RATE_LIMIT_WINDOW,
    index: CatalogIndex | None = None,
    disable_network_checkers: bool = False,
) -> ASGIApp:
    """Create the stateless Streamable HTTP Starlette/ASGI application."""
    http_index = index if index is not None else CatalogIndex(mode="http")
    total_categories = len(http_index.get_all_categories())

    server = create_server(
        transport_mode="http",
        cli_categories=cli_categories,
        all_categories=all_categories,
        index=http_index,
        disable_network_checkers=disable_network_checkers,
    )

    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def health_endpoint(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "version": __version__,
                "transport": "streamable-http",
                "stateless": True,
                "categories": total_categories,
            }
        )

    a2a_card_endpoint, a2a_rpc_endpoint = make_a2a_handlers(
        http_index=http_index,
        disable_network_checkers=disable_network_checkers,
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with server.session_manager.run():
            yield

    app: Any = Starlette(
        routes=[
            Route("/health", health_endpoint, methods=["GET"]),
            Route("/a2a", a2a_card_endpoint, methods=["GET"]),
            Route("/a2a", a2a_rpc_endpoint, methods=["POST"]),
            Mount("/", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    app = IPRateLimitMiddleware(
        app,
        max_requests=rate_limit_requests,
        window_seconds=rate_limit_window_seconds,
    )
    app = CORSMiddleware(
        app,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=[
            "*",
            "X-Toolbox24-Categories",
            "Mcp-Session-Id",
            "MCP-Protocol-Version",
            "A2A-Version",
            "Content-Type",
            "Authorization",
        ],
        expose_headers=["Mcp-Session-Id", "A2A-Version"],
    )
    return app


def run_http_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    disable_network_checkers: bool = False,
) -> None:
    """Run the stateless Streamable HTTP server via Uvicorn."""
    app = create_http_app(
        cli_categories=cli_categories,
        all_categories=all_categories,
        disable_network_checkers=disable_network_checkers,
    )
    uvicorn.run(app, host=host, port=port, log_level="info")
