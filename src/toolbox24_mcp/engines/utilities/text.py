"""Text transformation & extraction utilities (20 tools)."""

from __future__ import annotations

import random
import re
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.", " ": "/",
}
_MORSE_REV = {v: k for k, v in _MORSE.items()}

_UPSIDE_DOWN = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?,.",
    "ɐqɔpǝɟƃɥᴉɾʞlɯuodbɹsʇnʌʍxʎz∀qƆpƎℲפHIſʞ˥WNOԀQɹS┴∩ΛMX⅄Z0ƖᄅƐㄣϛ9ㄥ86¡¿'˙",
)


def _s(params: dict[str, Any]) -> str:
    return str(params.get("text", params.get("input", params.get("value", ""))))


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = _s(params)
    if func_name == "case_converter":
        mode = str(params.get("mode", "title")).strip().lower()
        if mode == "upper":
            res = text.upper()
        elif mode == "lower":
            res = text.lower()
        elif mode == "snake":
            res = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
        elif mode == "kebab":
            res = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
        elif mode == "camel":
            parts = re.split(r"[^a-zA-Z0-9]+", text)
            res = parts[0].lower() + "".join(p.capitalize() for p in parts[1:] if p) if parts else ""
        else:
            res = text.title()
        return {"mode": mode, "result": res}
    if func_name == "character_counter":
        words = text.split()
        return {
            "characters": len(text),
            "characters_no_spaces": len(text.replace(" ", "")),
            "words": len(words),
            "lines": len(text.splitlines()) if text else 0,
        }
    if func_name == "text_size_calculator":
        raw = text.encode("utf-8")
        return {"bytes": len(raw), "kilobytes": round(len(raw) / 1024.0, 6), "characters": len(text)}
    if func_name == "duplicate_lines_remover":
        seen: set[str] = set()
        out = []
        for line in text.splitlines():
            if line not in seen:
                seen.add(line)
                out.append(line)
        return {"result": "\n".join(out), "removed": len(text.splitlines()) - len(out)}
    if func_name == "text_separator":
        sep = str(params.get("separator", ","))
        new_sep = str(params.get("new_separator", "\n"))
        return {"result": new_sep.join(p.strip() for p in text.split(sep))}
    if func_name == "email_extractor":
        found = sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)))
        return {"emails": found, "count": len(found)}
    if func_name == "url_extractor":
        found = sorted(set(re.findall(r"https?://[^\s<>\"']+", text)))
        return {"urls": found, "count": len(found)}
    if func_name == "idn_punnycode_converter":
        mode = str(params.get("mode", "encode")).strip().lower()
        res = text.encode("idna").decode("ascii") if mode == "encode" else text.encode("ascii").decode("idna")
        return {"mode": mode, "result": res}
    if func_name == "list_alphabetizer":
        reverse = bool(params.get("reverse", False))
        lines = sorted(text.splitlines(), key=str.lower, reverse=reverse)
        return {"result": "\n".join(lines)}
    if func_name == "list_randomizer":
        lines = text.splitlines()
        random.shuffle(lines)
        return {"result": "\n".join(lines)}
    if func_name == "reverse_list":
        return {"result": "\n".join(reversed(text.splitlines()))}
    if func_name == "reverse_words":
        return {"result": " ".join(reversed(text.split()))}
    if func_name == "reverse_letters":
        return {"result": text[::-1]}
    if func_name == "palindrome_checker":
        cleaned = re.sub(r"[^a-zA-Z0-9]", "", text).lower()
        return {"is_palindrome": cleaned == cleaned[::-1], "normalized": cleaned}
    if func_name == "emojis_remover":
        cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", text)
        return {"result": cleaned}
    if func_name == "upside_down_text_generator":
        return {"result": text.translate(_UPSIDE_DOWN)[::-1]}
    if func_name == "cursive_text_generator":
        return {"result": "".join(chr(0x1D4D0 + ord(c) - 65) if "A" <= c <= "Z" else (chr(0x1D4EA + ord(c) - 97) if "a" <= c <= "z" else c) for c in text)}
    if func_name == "old_english_text_generator":
        return {"result": "".join(chr(0x1D56C + ord(c) - 65) if "A" <= c <= "Z" else (chr(0x1D586 + ord(c) - 97) if "a" <= c <= "z" else c) for c in text)}
    if func_name == "morse_converter":
        mode = str(params.get("mode", "encode")).strip().lower()
        if mode == "decode":
            res = "".join(_MORSE_REV.get(tok, "") for tok in text.strip().split())
        else:
            res = " ".join(_MORSE.get(ch, "") for ch in text.upper() if ch in _MORSE)
        return {"mode": mode, "result": res}
    if func_name == "text_to_speech":
        raise ToolError("text-to-speech requires browser Web Speech API and is not available in headless MCP mode.")
    raise ToolError(f"Unknown text utility: {func_name!r}")
