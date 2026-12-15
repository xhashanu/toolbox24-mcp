"""Stateless Streamable HTTP transport with Origin guard, body cap, IP rate limiting, and metrics."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from toolbox24_mcp import __version__
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server
from toolbox24_mcp.transports.a2a import make_a2a_handlers

_DEFAULT_RATE_LIMIT_REQUESTS = int(os.environ.get("TOOLBOX24_RATE_LIMIT_REQUESTS", "120"))
_DEFAULT_RATE_LIMIT_WINDOW = float(os.environ.get("TOOLBOX24_RATE_LIMIT_WINDOW", "60"))
_DEFAULT_MAX_BODY_BYTES = int(os.environ.get("TOOLBOX24_MAX_BODY_BYTES", "65536"))
_MAX_TRACKED_IPS = 4096

_LOCALHOST_ORIGIN_RE = re.compile(
    r"^https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?$",
    re.IGNORECASE,
)
_PUBLIC_DISCOVERY_PATHS = frozenset(
    {
        "/health",
        "/healthz",
        "/.well-known/mcp.json",
        "/.well-known/mcp/server-card.json",
    }
)


class _HttpMetrics:
    """Thread-safe lightweight atomic counters for /health and /healthz."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.monotonic()
        self.requests_total = 0
        self.errors_total = 0
        self.rate_limited_total = 0
        self.total_latency_ms = 0.0

    def record(self, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self.requests_total += 1
            self.total_latency_ms += latency_ms
            if status_code == 429:
                self.rate_limited_total += 1
            if status_code >= 400:
                self.errors_total += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = (self.total_latency_ms / self.requests_total) if self.requests_total else 0.0
            return {
                "uptime_seconds": round(time.monotonic() - self.started_at, 2),
                "requests_total": self.requests_total,
                "errors_total": self.errors_total,
                "rate_limited_total": self.rate_limited_total,
                "avg_latency_ms": round(avg_ms, 3),
            }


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


def _get_header(scope: Scope, name: bytes) -> str | None:
    target = name.lower()
    for raw_k, raw_v in scope.get("headers", ()):
        if raw_k.lower() == target:
            return raw_v.decode("latin-1", errors="ignore").strip() or None
    return None


def _parse_allowed_origins(allowed_origins: list[str] | None) -> tuple[bool, frozenset[str]]:
    if allowed_origins is not None:
        cleaned = [o.strip().rstrip("/") for o in allowed_origins if o.strip()]
        if "*" in cleaned:
            return True, frozenset()
        return False, frozenset(cleaned)

    env_val = os.environ.get("TOOLBOX24_ALLOWED_ORIGINS", "").strip()
    if env_val:
        parts = [p.strip().rstrip("/") for p in env_val.split(",") if p.strip()]
        if "*" in parts:
            return True, frozenset()
        return False, frozenset(parts)

    if os.environ.get("TOOLBOX24_PUBLIC_HTTP", "").strip() == "1":
        # Public unauthenticated HTTPS MCP endpoint: permit browser-based MCP clients (Claude, ChatGPT, Glama, Inspector)
        return True, frozenset()

    # Default local-safe mode: allow loopback origins only (requests without Origin still pass)
    return False, frozenset()


class OriginGuardMiddleware:
    """Validate browser Origin headers to block DNS-rebinding & CSRF while echoing allowed CORS headers."""

    def __init__(
        self,
        app: ASGIApp,
        allowed_origins: list[str] | None = None,
    ) -> None:
        self.app = app
        self.allow_all, self.exact_origins = _parse_allowed_origins(allowed_origins)

    def _is_origin_allowed(self, origin: str) -> bool:
        if self.allow_all:
            return True
        norm = origin.strip().rstrip("/")
        if norm in self.exact_origins:
            return True
        return bool(not self.exact_origins and _LOCALHOST_ORIGIN_RE.match(norm))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        origin = _get_header(scope, b"origin")
        method = scope.get("method", "GET")
        path = scope.get("path", "")
        is_public_discovery = path in _PUBLIC_DISCOVERY_PATHS and method in ("GET", "HEAD", "OPTIONS")

        if origin is not None and not is_public_discovery and not self._is_origin_allowed(origin):
            body = json.dumps(
                {
                    "error": "forbidden_origin",
                    "detail": f"Origin {origin!r} is not permitted by TOOLBOX24_ALLOWED_ORIGINS.",
                }
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        cors_headers: list[tuple[bytes, bytes]] = [
            (b"access-control-expose-headers", b"Mcp-Session-Id, A2A-Version"),
        ]
        if is_public_discovery:
            cors_headers.append((b"access-control-allow-origin", b"*"))
        elif origin is not None:
            cors_headers.extend(
                [
                    (b"access-control-allow-origin", origin.encode("latin-1")),
                    (b"vary", b"Origin"),
                ]
            )
        elif self.allow_all:
            cors_headers.append((b"access-control-allow-origin", b"*"))

        if method == "OPTIONS":
            preflight_headers = [
                *cors_headers,
                (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
                (
                    b"access-control-allow-headers",
                    b"Content-Type, Authorization, Mcp-Session-Id, MCP-Protocol-Version, X-Toolbox24-Categories, A2A-Version",
                ),
                (b"access-control-max-age", b"600"),
                (b"content-length", b"0"),
            ]
            await send({"type": "http.response.start", "status": 204, "headers": preflight_headers})
            await send({"type": "http.response.body", "body": b""})
            return

        async def _send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = list(message.get("headers", ()))
                existing_names = {k.lower() for k, _ in existing}
                for hk, hv in cors_headers:
                    if hk.lower() not in existing_names:
                        existing.append((hk, hv))
                message = {**message, "headers": existing}
            await send(message)

        await self.app(scope, receive, _send_with_cors)


class MaxBodySizeMiddleware:
    """Enforce a strict byte ceiling on HTTP request bodies (Content-Length + streaming)."""

    def __init__(self, app: ASGIApp, max_body_bytes: int = _DEFAULT_MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_body_bytes = max(1024, int(max_body_bytes))

    async def _send_413(self, send: Send) -> None:
        body = json.dumps(
            {
                "error": "payload_too_large",
                "detail": f"Request body exceeds maximum allowed size ({self.max_body_bytes} bytes).",
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        cl_raw = _get_header(scope, b"content-length")
        if cl_raw is not None:
            try:
                if int(cl_raw) > self.max_body_bytes:
                    await self._send_413(send)
                    return
            except ValueError:
                pass

        received_bytes = 0
        exceeded = False
        buffered: list[Message] = []

        # Pre-read body for POST/PUT/PATCH to enforce hard cap on chunked requests too
        if scope.get("method", "GET") in ("POST", "PUT", "PATCH"):
            while True:
                msg = await receive()
                if msg["type"] == "http.request":
                    chunk = msg.get("body", b"")
                    received_bytes += len(chunk)
                    if received_bytes > self.max_body_bytes:
                        exceeded = True
                        break
                    buffered.append(msg)
                    if not msg.get("more_body", False):
                        break
                else:
                    buffered.append(msg)
                    break

            if exceeded:
                await self._send_413(send)
                return

            idx = 0

            async def _replay_receive() -> Message:
                nonlocal idx
                if idx < len(buffered):
                    m = buffered[idx]
                    idx += 1
                    return m
                return await receive()

            await self.app(scope, _replay_receive, send)
            return

        await self.app(scope, receive, send)


class IPRateLimitMiddleware:
    """Bounded sliding-window IP rate-limiting ASGI middleware."""

    def __init__(
        self,
        app: ASGIApp,
        max_requests: int = _DEFAULT_RATE_LIMIT_REQUESTS,
        window_seconds: float = _DEFAULT_RATE_LIMIT_WINDOW,
        metrics: _HttpMetrics | None = None,
    ) -> None:
        self.app = app
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._metrics = metrics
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
        if path in _PUBLIC_DISCOVERY_PATHS or method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        t0 = time.perf_counter()
        client_ip = _extract_client_ip(scope)
        allowed, retry_after = self._is_allowed(client_ip, time.monotonic())
        if not allowed:
            if self._metrics is not None:
                self._metrics.record(429, (time.perf_counter() - t0) * 1000.0)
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

        status_code = 200

        async def _track_send(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
            await send(message)

        await self.app(scope, receive, _track_send)
        if self._metrics is not None:
            self._metrics.record(status_code, (time.perf_counter() - t0) * 1000.0)


def create_http_app(
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    rate_limit_requests: int = _DEFAULT_RATE_LIMIT_REQUESTS,
    rate_limit_window_seconds: float = _DEFAULT_RATE_LIMIT_WINDOW,
    max_body_bytes: int = _DEFAULT_MAX_BODY_BYTES,
    allowed_origins: list[str] | None = None,
    index: CatalogIndex | None = None,
    disable_network_checkers: bool = False,
) -> ASGIApp:
    """Create the stateless Streamable HTTP Starlette/ASGI application."""
    http_index = index if index is not None else CatalogIndex(mode="http")
    total_categories = len(http_index.get_all_categories())
    integrity = http_index.get_catalog_integrity()
    metrics = _HttpMetrics()

    server = create_server(
        transport_mode="http",
        cli_categories=cli_categories,
        all_categories=all_categories,
        index=http_index,
        disable_network_checkers=disable_network_checkers,
    )

    allowed_hosts_env = os.environ.get("TOOLBOX24_ALLOWED_HOSTS", "").strip()
    if allowed_hosts_env and allowed_hosts_env != "*":
        sec_settings = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[h.strip() for h in allowed_hosts_env.split(",") if h.strip()],
        )
    else:
        # OriginGuardMiddleware enforces browser Origin validation; keep Host check flexible for TestClient/Nginx
        sec_settings = TransportSecuritySettings(enable_dns_rebinding_protection=False)

    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=sec_settings,
    )

    async def health_endpoint(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "version": __version__,
                "transport": "streamable-http",
                "stateless": True,
                "categories": total_categories,
                "schema_version": integrity.get("schema_version"),
                "catalog_sha256": integrity.get("catalog_sha256"),
                "metrics": metrics.snapshot(),
            }
        )

    cached_server_card: dict[str, Any] | None = None

    async def server_card_endpoint(_request: Request) -> JSONResponse:
        nonlocal cached_server_card
        if cached_server_card is None:
            tools_list = await server.list_tools()
            total_catalog = int(integrity.get("total_catalog_tools") or 140196)
            cached_server_card = {
                "serverInfo": {
                    "name": "toolbox24-mcp",
                    "version": __version__,
                    "title": "ToolBox24 Metrology & Engineering MCP Server",
                    "description": (
                        f"ISO 80000 / NIST SP 811 scientific unit converter ({total_catalog:,}+ tools across "
                        f"{total_categories} categories), 78 Engineering Bridges, and 97 scientific calculators."
                    ),
                },
                "endpoint": "https://www.toolbox24.org/mcp",
                "transport": {
                    "type": "streamable-http",
                    "endpoint": "https://www.toolbox24.org/mcp",
                },
                "authentication": {
                    "required": False,
                    "type": "none",
                    "documentation": "https://www.toolbox24.org/auth.md",
                },
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "tools": [
                    {
                        "name": t.name,
                        "title": t.title,
                        "description": (t.description or "").split(".")[0].strip() + ".",
                    }
                    for t in tools_list
                ],
                "schema_version": integrity.get("schema_version"),
                "catalog_sha256": integrity.get("catalog_sha256"),
                "documentationUrl": "https://www.toolbox24.org/llms.txt",
            }
        return JSONResponse(
            cached_server_card,
            headers={"Cache-Control": "public, max-age=300"},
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
            Route("/health", health_endpoint, methods=["GET", "HEAD"]),
            Route("/healthz", health_endpoint, methods=["GET", "HEAD"]),
            Route("/.well-known/mcp.json", server_card_endpoint, methods=["GET", "HEAD"]),
            Route("/.well-known/mcp/server-card.json", server_card_endpoint, methods=["GET", "HEAD"]),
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
        metrics=metrics,
    )
    app = MaxBodySizeMiddleware(app, max_body_bytes=max_body_bytes)
    app = OriginGuardMiddleware(app, allowed_origins=allowed_origins)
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
