"""Developer & data format utilities (22 tools)."""

from __future__ import annotations

import html
import json
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_ROMAN_VALS = [
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
    (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
    (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
]


def _s(params: dict[str, Any]) -> str:
    return str(params.get("text", params.get("input", params.get("value", ""))))


def _int_to_roman(n: int) -> str:
    if not (1 <= n <= 3999):
        raise ToolError("Roman numerals support integers from 1 to 3999.")
    out = []
    for val, sym in _ROMAN_VALS:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def _roman_to_int(s: str) -> int:
    mapping = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total = 0
    prev = 0
    for ch in reversed(s.strip().upper()):
        if ch not in mapping:
            raise ToolError(f"Invalid Roman numeral character: {ch!r}")
        v = mapping[ch]
        total += -v if v < prev else v
        prev = v
    return total


def _number_to_words(n: int) -> str:
    if n == 0:
        return "zero"
    if n < 0:
        return "minus " + _number_to_words(-n)
    ones = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
    tens = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

    def _chunk(x: int) -> str:
        if x < 20:
            return ones[x]
        if x < 100:
            return tens[x // 10] + ("-" + ones[x % 10] if x % 10 else "")
        return ones[x // 100] + " hundred" + (" " + _chunk(x % 100) if x % 100 else "")

    parts = []
    for scale, name in [(10**9, "billion"), (10**6, "million"), (10**3, "thousand"), (1, "")]:
        if n >= scale:
            c, n = divmod(n, scale)
            parts.append((_chunk(c) + (" " + name if name else "")).strip())
    return " ".join(parts)


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = _s(params)
    if func_name == "json_validator_beautifier":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as exc:
            return {"valid": False, "error": str(exc)}
        return {"valid": True, "formatted": json.dumps(obj, indent=int(params.get("indent", 2)), ensure_ascii=False)}
    if func_name == "html_minifier":
        return {"result": re.sub(r">\s+<", "><", re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)).strip()}
    if func_name == "css_minifier":
        s = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        s = re.sub(r"\s+", " ", s)
        s = re.sub(r"\s*([{}:;,])\s*", r"\1", s)
        return {"result": s.strip()}
    if func_name == "js_minifier":
        s = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        s = re.sub(r"(?m)//.*$", "", s)
        s = re.sub(r"\s+", " ", s)
        return {"result": s.strip()}
    if func_name == "sql_beautifier":
        kws = ["SELECT", "FROM", "WHERE", "JOIN", "LEFT JOIN", "INNER JOIN", "GROUP BY", "ORDER BY", "LIMIT"]
        s = re.sub(r"\s+", " ", text).strip()
        for kw in kws:
            s = re.sub(rf"\b{kw}\b", f"\n{kw}", s, flags=re.IGNORECASE)
        return {"result": s.strip()}
    if func_name == "html_entity_converter":
        mode = str(params.get("mode", "encode")).strip().lower()
        return {"mode": mode, "result": html.escape(text) if mode == "encode" else html.unescape(text)}
    if func_name == "html_tags_remover":
        return {"result": re.sub(r"<[^>]+>", "", text)}
    if func_name == "markdown_to_html":
        s = re.sub(r"(?m)^###\s+(.+)$", r"<h3>\1</h3>", text)
        s = re.sub(r"(?m)^##\s+(.+)$", r"<h2>\1</h2>", s)
        s = re.sub(r"(?m)^#\s+(.+)$", r"<h1>\1</h1>", s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        return {"result": s}
    if func_name == "bbcode_to_html":
        s = re.sub(r"\[b\](.*?)\[/b\]", r"<strong>\1</strong>", text, flags=re.IGNORECASE | re.DOTALL)
        s = re.sub(r"\[i\](.*?)\[/i\]", r"<em>\1</em>", s, flags=re.IGNORECASE | re.DOTALL)
        s = re.sub(r"\[u\](.*?)\[/u\]", r"<u>\1</u>", s, flags=re.IGNORECASE | re.DOTALL)
        return {"result": s}
    if func_name == "url_parser":
        u = urllib.parse.urlparse(text)
        return {
            "scheme": u.scheme, "netloc": u.netloc, "hostname": u.hostname, "port": u.port,
            "path": u.path, "query": urllib.parse.parse_qs(u.query), "fragment": u.fragment,
        }
    if func_name == "user_agent_parser":
        is_mobile = bool(re.search(r"Mobile|Android|iPhone|iPad", text, re.IGNORECASE))
        browser = next((b for b in ("Edg", "Chrome", "Firefox", "Safari", "curl") if b in text), "Unknown")
        return {"user_agent": text, "browser": browser, "is_mobile": is_mobile}
    if func_name == "unix_timestamp_to_date":
        ts = float(params.get("timestamp", text or "0"))
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return {"timestamp": ts, "iso_utc": dt.isoformat(), "rfc2822": dt.strftime("%a, %d %b %Y %H:%M:%S GMT")}
    if func_name == "date_to_unix_timestamp":
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return {"date": text, "unix_timestamp": int(dt.timestamp())}
    if func_name == "ascii_converter":
        return {"ascii_codes": [ord(c) for c in text], "hex": " ".join(f"{ord(c):02x}" for c in text)}
    if func_name == "binary_converter":
        return {"binary": " ".join(f"{ord(c):08b}" for c in text)}
    if func_name == "decimal_converter":
        return {"decimal": " ".join(str(ord(c)) for c in text)}
    if func_name == "hex_converter":
        return {"hex": text.encode("utf-8").hex()}
    if func_name == "octal_converter":
        return {"octal": " ".join(f"{ord(c):o}" for c in text)}
    if func_name == "number_to_roman_numerals":
        return {"result": _int_to_roman(int(params.get("number", text or "1")))}
    if func_name == "roman_numerals_to_number":
        return {"result": _roman_to_int(text)}
    if func_name == "number_to_words_converter":
        return {"result": _number_to_words(int(params.get("number", text or "0")))}
    if func_name == "color_converter":
        from toolbox24_mcp.engines import units

        return units.convert_color(text or "#2563eb", str(params.get("from_unit", "hex")), str(params.get("to_unit", "rgb")))
    raise ToolError(f"Unknown developer utility: {func_name!r}")
