"""Security hardening, conditional schema validation, metadata & provenance tests (Phase 1)."""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.utilities import checkers, media
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server


@pytest.mark.asyncio
async def test_bridge_if_then_schema_and_custom_value_enforcement(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)
        sch = (
            await srv.call_tool("get_tool_schema", {"tool_id": "bridge:pressure_hydraulic_force"})
        ).structured_content["input_schema"]
        assert sch["if"] == {"properties": {"preset": {"const": "custom"}}}
        assert sch["then"] == {"required": ["custom_value"]}
        assert sch["properties"]["custom_value"]["exclusiveMinimum"] == 0

        # Missing custom_value when preset="custom" must raise ToolError instead of silent 0.01 fallback
        with pytest.raises(ToolError, match="custom_value"):
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "bridge:pressure_hydraulic_force",
                    "params": {"value": 100, "input_unit": "bar", "preset": "custom"},
                },
            )

        # Valid custom_value works and carries standardized envelope
        ok = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "bridge:pressure_hydraulic_force",
                    "params": {"value": 100, "input_unit": "bar", "preset": "custom", "custom_value": 0.002},
                },
            )
        ).structured_content
        assert ok["success"] is True
        assert ok["provenance"]["formula"]
        assert ok["execution"]["duration_ms"] >= 0
        assert ok["outputs"]["primary_value"] == pytest.approx(20_000.0, rel=1e-9)


def test_ssrf_redirect_handler_blocks_private_and_metadata_targets():
    handler = checkers._SSRFGuardedRedirectHandler()
    req = urllib.request.Request("https://example.com")

    with pytest.raises(ToolError, match="SSRF blocked"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/admin")

    with pytest.raises(ToolError, match="SSRF blocked"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")

    with pytest.raises(ToolError, match="SSRF blocked"):
        handler.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")

    # Exceeding max redirect hops is blocked
    with patch.object(checkers, "validate_public_host", return_value=["93.184.216.34"]):
        req._ssrf_hops = 5  # type: ignore[attr-defined]
        with pytest.raises(ToolError, match="maximum redirect hops"):
            handler.redirect_request(req, None, 302, "Found", {}, "https://example.org/next")


def test_media_enforces_byte_and_pixel_limits():
    oversized_b64 = "A" * (((media.MAX_IMAGE_BYTES + 1024) // 3) * 4 + 32)
    with pytest.raises(ToolError, match="exceeds maximum allowed size"):
        media.execute("image_to_base64", {"data_base64": oversized_b64})

    # Decompression bomb / oversized dimension check via mocked Image.open
    fake_img = MagicMock()
    fake_img.width = 10_000
    fake_img.height = 10_000  # 100 MP > 25 MP cap
    fake_pil = MagicMock()
    fake_pil.open.return_value = fake_img
    tiny_gif = base64.b64encode(b"GIF89a\x01\x00\x01\x00\x00\x00\x00;").decode("ascii")
    with patch.object(media, "_require_pillow", return_value=fake_pil), pytest.raises(
        ToolError, match="pixel limit"
    ):
        media.execute("image_optimizer", {"data_base64": tiny_gif})

    # Normal 1x1 GIF round-trip succeeds if Pillow installed
    try:
        from PIL import Image
    except ImportError:
        return
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), color=(10, 20, 30)).save(buf, format="PNG")
    res = media.execute("exif_reader", {"data_base64": base64.b64encode(buf.getvalue()).decode("ascii")})
    assert res["size"] == [2, 2]


@pytest.mark.asyncio
async def test_category_metadata_and_currency_sound_provenance(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        cats = (await srv.call_tool("list_categories", {})).structured_content
        currency_cat = next(c for c in cats["categories"] if c["slug"] == "currency")
        assert currency_cat["registered_tool_count"] == 0
        assert currency_cat["virtual_route_count"] > 10_000
        assert currency_cat["active_route_count"] == currency_cat["active_pair_count"]
        assert currency_cat["executable_tool_count"] == currency_cat["active_pair_count"]

        # Offline static currency provenance
        conv_static = (
            await srv.call_tool("convert_units", {"value": 100, "from_unit": "USD", "to_unit": "EUR"})
        ).structured_content
        assert conv_static["provenance"]["currency_rate_source"] == "catalog_static_snapshot"
        assert conv_static["citation"]["rate_source"] == "catalog_static_snapshot"
        assert "static catalog snapshot" in (conv_static["disambiguation"] or "")

        # Cached ECB rate provenance (mocked ~/.cache/toolbox24/rates.json)
        cache_dir = Path.home() / ".cache" / "toolbox24"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "rates.json").write_text(
            json.dumps(
                {
                    "base": "USD",
                    "source": "ecb_daily_feed",
                    "date": "2026-12-15",
                    "fetched_at": time.time(),
                    "rates": {"USD": 1.0, "EUR": 0.92},
                }
            ),
            encoding="utf-8",
        )
        conv_live = (
            await srv.call_tool("convert_units", {"value": 100, "from_unit": "USD", "to_unit": "EUR"})
        ).structured_content
        assert conv_live["value"] == pytest.approx(92.0, rel=1e-9)
        assert conv_live["provenance"]["currency_rate_source"] == "ecb_daily_feed"
        assert conv_live["provenance"]["currency_rate_date"] == "2026-12-15"

        # Sound level-ratio disambiguation
        snd = (
            await srv.call_tool("convert_units", {"value": 1, "from_unit": "B", "to_unit": "dB"})
        ).structured_content
        assert snd["value"] == pytest.approx(10.0, rel=1e-9)
        assert "level-ratio" in (snd["disambiguation"] or "")
