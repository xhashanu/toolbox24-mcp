"""Generator & cryptographic hash utilities (31 tools)."""

from __future__ import annotations

import hashlib
import random
import re
import secrets
import string
import urllib.parse
import uuid
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_HASH_MAP = {
    "md5_generator": "md5",
    "sha1_generator": "sha1",
    "sha224_generator": "sha224",
    "sha256_generator": "sha256",
    "sha384_generator": "sha384",
    "sha512_generator": "sha512",
    "sha3_224_generator": "sha3_224",
    "sha3_256_generator": "sha3_256",
    "sha3_384_generator": "sha3_384",
    "sha3_512_generator": "sha3_512",
    "sha512_224_generator": "sha512_224",
    "sha512_256_generator": "sha512_256",
    "ripemd160_generator": "ripemd160",
    "md4_generator": "md4",
    "md2_generator": "md2",
    "ripemd128_generator": "ripemd128",
    "ripemd256_generator": "ripemd256",
    "ripemd320_generator": "ripemd320",
    "whirlpool_generator": "whirlpool",
}

_LOREM = (
    "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt "
    "ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco "
    "laboris nisi ut aliquip ex ea commodo consequat."
)


def _s(params: dict[str, Any], key: str = "text", default: str = "") -> str:
    return str(params.get(key, params.get("input", params.get("value", default))))


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    if func_name in _HASH_MAP:
        alg = _HASH_MAP[func_name]
        data = _s(params).encode("utf-8")
        try:
            h = hashlib.new(alg, data).hexdigest()
        except ValueError as exc:
            raise ToolError(f"Hash algorithm {alg!r} is not supported by this OpenSSL build.") from exc
        return {"algorithm": alg, "hexdigest": h}
    if func_name == "bcrypt_generator":
        pwd = _s(params, "password", _s(params)).encode("utf-8")
        salt = secrets.token_bytes(16)
        dk = hashlib.scrypt(pwd, salt=salt, n=16384, r=8, p=1, dklen=32)
        return {"algorithm": "scrypt", "salt_hex": salt.hex(), "hash_hex": dk.hex()}
    if func_name == "uuid_v4_generator":
        count = max(1, min(100, int(params.get("count", 1))))
        items = [str(uuid.uuid4()) for _ in range(count)]
        return {"uuid": items[0], "uuids": items}
    if func_name == "password_generator":
        length = max(4, min(256, int(params.get("length", 16))))
        chars = string.ascii_letters + string.digits + ("!@#$%^&*()-_=+" if params.get("symbols", True) else "")
        pwd = "".join(secrets.choice(chars) for _ in range(length))
        return {"password": pwd, "length": length}
    if func_name == "random_number_generator":
        lo, hi = int(params.get("min", 1)), int(params.get("max", 100))
        if lo > hi:
            raise ToolError("min must be <= max.")
        return {"value": random.randint(lo, hi), "min": lo, "max": hi}
    if func_name == "slug_generator":
        raw = _s(params)
        slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
        return {"slug": slug}
    if func_name == "lorem_ipsum_generator":
        paragraphs = max(1, min(20, int(params.get("paragraphs", 1))))
        return {"text": "\n\n".join([_LOREM] * paragraphs)}
    if func_name == "utm_link_generator":
        base = _s(params, "url", "https://www.toolbox24.org")
        qs = {k: str(params[k]) for k in ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content") if params.get(k)}
        sep = "&" if "?" in base else "?"
        return {"url": f"{base}{sep}{urllib.parse.urlencode(qs)}" if qs else base}
    if func_name == "mailto_link_generator":
        to = _s(params, "email", "hello@example.com")
        qs = {k: str(params[k]) for k in ("subject", "body", "cc", "bcc") if params.get(k)}
        return {"url": f"mailto:{to}" + (f"?{urllib.parse.urlencode(qs)}" if qs else "")}
    if func_name == "whatsapp_link_generator":
        phone = re.sub(r"[^0-9]", "", _s(params, "phone", ""))
        msg = _s(params, "message", "")
        return {"url": f"https://wa.me/{phone}" + (f"?text={urllib.parse.quote(msg)}" if msg else "")}
    if func_name == "paypal_link_generator":
        user = _s(params, "username", "toolbox24")
        amt = params.get("amount")
        return {"url": f"https://paypal.me/{user}" + (f"/{amt}" if amt else "")}
    if func_name == "youtube_timestamp_link_generator":
        url = _s(params, "url", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        sec = int(params.get("seconds", 0))
        sep = "&" if "?" in url else "?"
        return {"url": f"{url}{sep}t={sec}s"}
    if func_name == "signature_generator":
        name = _s(params, "name", "ToolBox24")
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="80"><text x="16" y="52" font-family="cursive" font-size="36">{name}</text></svg>'
        return {"svg": svg}
    raise ToolError(f"Unknown generator utility: {func_name!r}")
