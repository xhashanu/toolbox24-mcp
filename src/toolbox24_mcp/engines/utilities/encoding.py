"""Encoding & decoding utilities (4 tools)."""

from __future__ import annotations

import base64
import urllib.parse
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError


def _s(params: dict[str, Any]) -> str:
    return str(params.get("text", params.get("input", params.get("value", ""))))


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = _s(params)
    if func_name == "base64_encoder":
        return {"result": base64.b64encode(text.encode("utf-8")).decode("ascii")}
    if func_name == "base64_decoder":
        try:
            decoded = base64.b64decode(text.encode("ascii"), validate=True).decode("utf-8", errors="replace")
        except (ValueError, UnicodeDecodeError) as exc:
            raise ToolError(f"Invalid Base64 input: {exc}") from exc
        return {"result": decoded}
    if func_name == "url_encoder":
        return {"result": urllib.parse.quote(text, safe="")}
    if func_name == "url_decoder":
        return {"result": urllib.parse.unquote(text)}
    raise ToolError(f"Unknown encoding utility: {func_name!r}")
