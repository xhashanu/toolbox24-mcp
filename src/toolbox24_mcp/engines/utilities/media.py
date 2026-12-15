"""Media & image utilities (optional Pillow extra: pip/uvx 'toolbox24-mcp[media]')."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MiB hard cap
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP decompression bomb cap

_FMT_MAP = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "bmp": "BMP",
    "gif": "GIF",
    "ico": "ICO",
    "tiff": "TIFF",
    "tga": "TGA",
    "avif": "AVIF",
    "heic": "HEIF",
}


def _require_pillow() -> Any:
    try:
        from PIL import Image
    except ImportError as exc:
        raise ToolError(
            "Install media support with: uvx 'toolbox24-mcp[media]' or use https://www.toolbox24.org/mcp"
        ) from exc
    return Image


def _load_bytes(params: dict[str, Any], transport_mode: str) -> bytes:
    if "data_base64" in params or "base64" in params:
        b64 = str(params.get("data_base64", params.get("base64", ""))).strip()
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        max_b64_len = ((MAX_IMAGE_BYTES + 2) // 3) * 4 + 16
        if len(b64) > max_b64_len:
            raise ToolError(f"Encoded image payload exceeds maximum allowed size ({MAX_IMAGE_BYTES} bytes).")
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise ToolError(f"Invalid base64 image payload: {exc}") from exc
        if len(raw) > MAX_IMAGE_BYTES:
            raise ToolError(f"Decoded image payload ({len(raw)} bytes) exceeds {MAX_IMAGE_BYTES} byte limit.")
        return raw
    if "path" in params:
        if transport_mode == "http":
            raise ToolError("Local file paths are not allowed in remote HTTP mode; pass 'data_base64' instead.")
        p = Path(str(params["path"])).expanduser().resolve()
        if not p.is_file():
            raise ToolError(f"File not found: {p}")
        size = p.stat().st_size
        if size > MAX_IMAGE_BYTES:
            raise ToolError(f"Image file ({size} bytes) exceeds {MAX_IMAGE_BYTES} byte limit.")
        return p.read_bytes()
    raise ToolError("Provide 'data_base64' (or local 'path' in stdio mode).")


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    transport_mode = str((context or {}).get("transport_mode", "stdio"))

    if func_name == "color_picker":
        from toolbox24_mcp.engines import units

        val = str(params.get("color", params.get("value", "#2563eb")))
        return {
            "hex": units.convert_color(val, "hex", "hex")[0],
            "rgb": units.convert_color(val, "hex", "rgb")[0],
            "hsl": units.convert_color(val, "hex", "hsl")[0],
        }
    if func_name == "youtube_thumbnail_downloader":
        raw = str(params.get("url", params.get("video_id", ""))).strip()
        m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", raw)
        vid = m.group(1) if m else raw
        if len(vid) != 11:
            raise ToolError("Provide a valid YouTube URL or 11-character video_id.")
        return {
            "video_id": vid,
            "maxresdefault": f"https://img.youtube.com/vi/{vid}/maxresdefault.jpg",
            "hqdefault": f"https://img.youtube.com/vi/{vid}/hqdefault.jpg",
        }
    if func_name in ("qr_code_reader", "barcode_reader"):
        raise ToolError(f"{func_name} requires a native optical decoder and is not available in pure-Python MCP mode.")
    if func_name == "image_to_base64":
        raw = _load_bytes(params, transport_mode)
        return {"base64": base64.b64encode(raw).decode("ascii"), "bytes": len(raw)}
    if func_name == "base64_to_image":
        raw = _load_bytes(params, transport_mode)
        return {"bytes": len(raw), "valid": True}

    Image = _require_pillow()
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    raw = _load_bytes(params, transport_mode)
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception as exc:
        raise ToolError(f"Unable to decode image payload: {exc}") from exc
    if (img.width * img.height) > MAX_IMAGE_PIXELS:
        raise ToolError(
            f"Image dimensions ({img.width}x{img.height} = {img.width * img.height} px) exceed {MAX_IMAGE_PIXELS} pixel limit."
        )

    if func_name == "exif_reader":
        exif = img.getexif()
        return {"format": img.format, "size": list(img.size), "mode": img.mode, "exif": {str(k): str(v) for k, v in exif.items()}}

    if func_name == "image_optimizer":
        buf = io.BytesIO()
        fmt = img.format or "PNG"
        img.save(buf, format=fmt, optimize=True, quality=int(params.get("quality", 85)))
        out = buf.getvalue()
        return {"original_bytes": len(raw), "optimized_bytes": len(out), "data_base64": base64.b64encode(out).decode("ascii")}

    m = re.match(r"^([a-z0-9]+)_to_([a-z0-9]+)$", func_name)
    if m:
        target_ext = m.group(2)
        pil_fmt = _FMT_MAP.get(target_ext)
        if not pil_fmt:
            raise ToolError(f"Unsupported target format: {target_ext!r}")
        if pil_fmt == "JPEG" and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format=pil_fmt)
        out = buf.getvalue()
        return {"target_format": target_ext, "bytes": len(out), "data_base64": base64.b64encode(out).decode("ascii")}

    raise ToolError(f"Unknown media utility: {func_name!r}")
