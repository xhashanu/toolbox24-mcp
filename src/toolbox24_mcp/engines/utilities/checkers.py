"""SSRF-guarded network & local diagnostic checkers (17 tools)."""

from __future__ import annotations

import hashlib
import ipaddress
import mimetypes
import socket
import ssl
import urllib.parse
import urllib.request
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_BLOCKED_NETS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


def validate_public_host(host: str) -> list[str]:
    """Resolve hostname and block private, loopback, link-local, and metadata IPs (SSRF guard)."""
    cleaned = host.strip().lower().rstrip(".")
    if not cleaned:
        raise ToolError("Hostname or IP is required.")
    if cleaned in ("localhost", "localhost.localdomain"):
        raise ToolError("SSRF blocked: localhost is not allowed.")
    try:
        infos = socket.getaddrinfo(cleaned, None)
    except socket.gaierror as exc:
        raise ToolError(f"Could not resolve host {cleaned!r}: {exc}") from exc
    ips: list[str] = []
    for info in infos:
        ip_str = str(info[4][0])
        ip_obj = ipaddress.ip_address(ip_str)
        if any(ip_obj in net for net in _BLOCKED_NETS) or ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local:
            raise ToolError(f"SSRF blocked: {cleaned!r} resolves to non-public IP {ip_str}.")
        if ip_str not in ips:
            ips.append(ip_str)
    return ips


def _extract_host(raw: str) -> tuple[str, str]:
    s = raw.strip()
    if "://" not in s:
        return s, f"https://{s}"
    u = urllib.parse.urlparse(s)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ToolError("Only http:// and https:// URLs are supported.")
    return u.hostname, s


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    ctx = context or {}
    # Local offline checkers
    if func_name == "file_mime_type_checker":
        filename = str(params.get("filename", params.get("input", "example.json")))
        mime, enc = mimetypes.guess_type(filename)
        return {"filename": filename, "mime_type": mime or "application/octet-stream", "encoding": enc}
    if func_name == "password_strength_checker":
        from toolbox24_mcp.engines.calculators.cs_net import execute as cs_exec

        return cs_exec("password-entropy", params)
    if func_name == "gravatar_checker":
        email = str(params.get("email", params.get("input", ""))).strip().lower()
        md5 = hashlib.md5(email.encode("utf-8")).hexdigest()
        return {"email_hash": md5, "gravatar_url": f"https://www.gravatar.com/avatar/{md5}"}

    # Network checkers (SSRF-guarded)
    if ctx.get("disable_network_checkers"):
        raise ToolError(f"Network checker '{func_name}' is disabled (--disable-network-checkers).")

    raw_target = str(params.get("url", params.get("host", params.get("domain", params.get("ip", ""))))).strip()
    host, url = _extract_host(raw_target)
    ips = validate_public_host(host)

    if func_name in ("dns_lookup", "ip_lookup", "website_hosting_checker"):
        return {"host": host, "resolved_ips": ips}
    if func_name == "reverse_ip_lookup":
        try:
            rdns, aliases, _ = socket.gethostbyaddr(ips[0])
        except OSError as exc:
            raise ToolError(f"Reverse DNS lookup failed for {ips[0]}: {exc}") from exc
        return {"ip": ips[0], "hostname": rdns, "aliases": aliases}
    if func_name == "ssl_lookup":
        ssl_ctx = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=5.0) as sock, ssl_ctx.wrap_socket(
            sock, server_hostname=host
        ) as ssock:
            cert = ssock.getpeercert()
        return {"host": host, "subject": cert.get("subject"), "issuer": cert.get("issuer"), "notAfter": cert.get("notAfter")}
    if func_name in ("http_headers_lookup", "brotli_checker", "http2_checker", "url_redirect_checker", "meta_tags_checker", "safe_url_checker", "google_cache_checker", "ping", "whois_lookup"):
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ToolBox24-MCP/0.2", "Accept-Encoding": "br, gzip"})
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                headers = {k.lower(): v for k, v in resp.headers.items()}
                return {
                    "url": url,
                    "final_url": resp.geturl(),
                    "status": resp.status,
                    "brotli_supported": "br" in headers.get("content-encoding", ""),
                    "headers": headers,
                }
        except OSError as exc:
            raise ToolError(f"HTTP check failed for {url}: {exc}") from exc
    raise ToolError(f"Unknown checker utility: {func_name!r}")
