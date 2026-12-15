"""Computer science & networking calculators (10 tools)."""

from __future__ import annotations

import ipaddress
import math
import struct
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_programmer(params: dict[str, Any]) -> dict[str, Any]:
    val = int(str(params.get("value", "0")), int(params.get("base", 10)))
    op = str(params.get("operation", "convert")).strip().lower()
    if op == "convert":
        res = val
    else:
        b = int(str(params.get("b", "0")), int(params.get("base", 10)))
        if op == "and":
            res = val & b
        elif op == "or":
            res = val | b
        elif op == "xor":
            res = val ^ b
        elif op == "lshift":
            res = val << b
        elif op == "rshift":
            res = val >> b
        else:
            raise ToolError(f"Unsupported bitwise operation: {op!r}")
    return {"dec": res, "hex": hex(res), "bin": bin(res), "oct": oct(res)}


def _calc_ip_subnet(params: dict[str, Any]) -> dict[str, Any]:
    cidr = str(params.get("cidr", params.get("ip", "192.168.1.0/24"))).strip()
    net = ipaddress.IPv4Network(cidr, strict=False)
    usable = max(0, net.num_addresses - 2) if net.prefixlen < 31 else net.num_addresses
    return {
        "network": str(net.network_address),
        "broadcast": str(net.broadcast_address),
        "netmask": str(net.netmask),
        "prefix_length": net.prefixlen,
        "total_addresses": net.num_addresses,
        "usable_hosts": usable,
    }


def _calc_ipv6_subnet(params: dict[str, Any]) -> dict[str, Any]:
    cidr = str(params.get("cidr", "2001:db8::/64")).strip()
    net = ipaddress.IPv6Network(cidr, strict=False)
    return {
        "network": str(net.network_address),
        "expanded": net.network_address.exploded,
        "prefix_length": net.prefixlen,
        "total_addresses": str(net.num_addresses),
    }


def _calc_llm_vram(params: dict[str, Any]) -> dict[str, Any]:
    params_b = _f(params, "parameters_b", 7.0)
    bits = _f(params, "quantization_bits", 16.0)
    overhead = _f(params, "overhead_factor", 1.2)
    weights_gb = (params_b * 1e9 * (bits / 8.0)) / (1024**3)
    total_gb = weights_gb * overhead
    return {"weights_gb": round(weights_gb, 3), "estimated_total_vram_gb": round(total_gb, 3)}


def _calc_raid_capacity(params: dict[str, Any]) -> dict[str, Any]:
    level = str(params.get("raid_level", "5")).strip().upper().removeprefix("RAID")
    drives = int(params.get("drives", 4))
    size_tb = _f(params, "drive_size_tb", 4.0)
    if level == "0":
        usable, fault = drives * size_tb, 0
    elif level == "1":
        usable, fault = size_tb, drives - 1
    elif level == "5":
        if drives < 3:
            raise ToolError("RAID 5 requires at least 3 drives.")
        usable, fault = (drives - 1) * size_tb, 1
    elif level == "6":
        if drives < 4:
            raise ToolError("RAID 6 requires at least 4 drives.")
        usable, fault = (drives - 2) * size_tb, 2
    elif level == "10":
        if drives < 4 or drives % 2 != 0:
            raise ToolError("RAID 10 requires an even number of >= 4 drives.")
        usable, fault = (drives // 2) * size_tb, 1
    else:
        raise ToolError(f"Unsupported RAID level: {level!r}")
    return {"raid_level": f"RAID {level}", "usable_tb": usable, "raw_tb": drives * size_tb, "fault_tolerance_drives": fault}


def _calc_data_transfer_time(params: dict[str, Any]) -> dict[str, Any]:
    size_gb = _f(params, "size_gb", 10.0)
    speed_mbps = _f(params, "speed_mbps", 100.0)
    if speed_mbps <= 0:
        raise ToolError("speed_mbps must be > 0.")
    bits = size_gb * 8.0 * 1000.0  # megabits
    sec = bits / speed_mbps
    return {"seconds": round(sec, 4), "minutes": round(sec / 60.0, 4), "hours": round(sec / 3600.0, 6)}


def _calc_ieee_754(params: dict[str, Any]) -> dict[str, Any]:
    val = _f(params, "value", 3.14)
    precision = int(params.get("bits", 32))
    if precision == 64:
        packed = struct.pack(">d", val)
        bits_str = f"{int.from_bytes(packed, 'big'):064b}"
        sign, exp, mant = bits_str[0], bits_str[1:12], bits_str[12:]
    else:
        packed = struct.pack(">f", val)
        bits_str = f"{int.from_bytes(packed, 'big'):032b}"
        sign, exp, mant = bits_str[0], bits_str[1:9], bits_str[9:]
    return {"value": val, "bits": precision, "hex": packed.hex().upper(), "sign": sign, "exponent": exp, "mantissa": mant}


def _calc_password_entropy(params: dict[str, Any]) -> dict[str, Any]:
    pwd = str(params.get("password", ""))
    pool = 0
    classes: list[str] = []
    if any(c.islower() for c in pwd):
        pool += 26
        classes.append("lowercase")
    if any(c.isupper() for c in pwd):
        pool += 26
        classes.append("uppercase")
    if any(c.isdigit() for c in pwd):
        pool += 10
        classes.append("digits")
    if any(not c.isalnum() for c in pwd):
        pool += 32
        classes.append("symbols")
    theoretical_bits = len(pwd) * math.log2(pool) if pwd and pool > 0 else 0.0
    unique_chars = len(set(pwd))
    has_repeat_run = any(pwd[i] == pwd[i + 1] == pwd[i + 2] for i in range(max(0, len(pwd) - 2)))
    return {
        "length": len(pwd),
        "unique_characters": unique_chars,
        "character_classes": classes,
        "charset_size": pool,
        "theoretical_random_pool_bits": round(theoretical_bits, 2),
        "has_repeated_run": has_repeat_run,
        "disclaimer": (
            "Combinatorial pool bit bound assumes independent uniform random selection; "
            "it does NOT measure real-world password strength, dictionary resistance, or crack time."
        ),
    }


_CRON_MACROS: dict[str, str] = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_DOW_NAMES = {
    "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6,
}


def _parse_cron_atom(tok: str, lo: int, hi: int, names: dict[str, int] | None, normalize_dow: bool) -> int:
    low = tok.strip().lower()
    if names and low in names:
        val = names[low]
    else:
        if not low.lstrip("+-").isdigit() or low.startswith("+"):
            raise ToolError(f"Invalid cron token {tok!r}.")
        val = int(low)
    if normalize_dow and val == 7:
        return 0
    if not (lo <= val <= hi):
        raise ToolError(f"Cron value {tok!r} out of valid range [{lo}, {hi}].")
    return val


def _parse_cron_field(field: str, lo: int, hi: int, names: dict[str, int] | None = None, normalize_dow: bool = False) -> set[int]:
    if not field:
        raise ToolError("Empty cron field.")
    values: set[int] = set()
    for part in field.split(","):
        if not part:
            raise ToolError(f"Empty list item in cron field {field!r}.")
        if "/" in part:
            pieces = part.split("/")
            if len(pieces) != 2 or not pieces[1].isdigit():
                raise ToolError(f"Invalid step syntax in cron field {part!r}.")
            step = int(pieces[1])
            if step <= 0:
                raise ToolError(f"Cron step must be > 0 in {part!r}.")
            base = pieces[0]
        else:
            step = 1
            base = part

        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            bounds = base.split("-")
            if len(bounds) != 2:
                raise ToolError(f"Invalid range in cron field {part!r}.")
            start = _parse_cron_atom(bounds[0], lo, hi, names, normalize_dow)
            end = _parse_cron_atom(bounds[1], lo, hi, names, normalize_dow)
            if start > end:
                raise ToolError(f"Cron range start > end in {part!r}.")
        else:
            val = _parse_cron_atom(base, lo, hi, names, normalize_dow)
            if step > 1:
                start, end = val, hi
            else:
                values.add(val)
                continue
        eff_hi = 6 if normalize_dow and end == 7 else end
        values.update(range(start, eff_hi + 1, step))
    if not values:
        raise ToolError(f"Cron field {field!r} produced no valid values.")
    return values


def _calc_cron_expression(params: dict[str, Any]) -> dict[str, Any]:
    from datetime import datetime, timedelta, timezone

    raw_expr = str(params.get("expression", "0 9 * * 1-5")).strip()
    expanded = _CRON_MACROS.get(raw_expr.lower(), raw_expr)
    parts = expanded.split()
    if len(parts) != 5:
        raise ToolError("Standard cron expression must have 5 space-separated fields: min hour dom month dow (or @daily/@hourly/...).")

    mins = _parse_cron_field(parts[0], 0, 59)
    hours = _parse_cron_field(parts[1], 0, 23)
    doms = _parse_cron_field(parts[2], 1, 31)
    months = _parse_cron_field(parts[3], 1, 12, _MONTH_NAMES)
    dows = _parse_cron_field(parts[4], 0, 7, _DOW_NAMES, normalize_dow=True)

    dom_restricted = parts[2] != "*"
    dow_restricted = parts[4] != "*"

    next_count = max(1, min(25, int(params.get("next_runs", 10))))
    start_after_raw = params.get("start_after_utc")
    if start_after_raw:
        cursor = datetime.fromisoformat(str(start_after_raw).replace("Z", "+00:00"))
        if cursor.tzinfo is None:
            cursor = cursor.replace(tzinfo=timezone.utc)
        cursor = cursor.astimezone(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=1)
    else:
        cursor = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=1)

    runs: list[str] = []
    # Bound search to 4 years (~2.1M min) by stepping month/day quickly
    limit_dt = cursor + timedelta(days=366 * 4)
    while cursor <= limit_dt and len(runs) < next_count:
        if cursor.month not in months:
            # Advance to 1st of next month
            if cursor.month == 12:
                cursor = cursor.replace(year=cursor.year + 1, month=1, day=1, hour=0, minute=0)
            else:
                cursor = cursor.replace(month=cursor.month + 1, day=1, hour=0, minute=0)
            continue
        cron_dow = (cursor.weekday() + 1) % 7  # Python Mon=0..Sun=6 -> Cron Sun=0..Sat=6
        dom_ok = cursor.day in doms
        dow_ok = cron_dow in dows
        day_ok = (dom_ok or dow_ok) if (dom_restricted and dow_restricted) else (dom_ok and dow_ok)
        if not day_ok:
            cursor = (cursor + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if cursor.hour not in hours:
            cursor = (cursor + timedelta(hours=1)).replace(minute=0)
            continue
        if cursor.minute not in mins:
            cursor += timedelta(minutes=1)
            continue
        runs.append(cursor.isoformat().replace("+00:00", "Z"))
        cursor += timedelta(minutes=1)

    names = ["minute", "hour", "day_of_month", "month", "day_of_week"]
    fields = dict(zip(names, parts, strict=True))
    desc = f"At minute(s) {parts[0]}, hour(s) {parts[1]}, day-of-month {parts[2]}, month {parts[3]}, day-of-week {parts[4]} (UTC)."
    return {
        "expression": raw_expr,
        "normalized_expression": expanded,
        "fields": fields,
        "valid": True,
        "description": desc,
        "next_runs_utc": runs,
    }


def _calc_css_unit(params: dict[str, Any]) -> dict[str, Any]:
    val = _f(params, "value", 16.0)
    from_u = str(params.get("from_unit", "px")).strip().lower()
    to_u = str(params.get("to_unit", "rem")).strip().lower()
    root_px = _f(params, "root_font_size_px", 16.0)
    to_px = {"px": 1.0, "rem": root_px, "em": root_px, "pt": 96.0 / 72.0, "in": 96.0, "cm": 96.0 / 2.54, "mm": 96.0 / 25.4}
    if from_u not in to_px or to_u not in to_px:
        raise ToolError(f"Unsupported CSS unit: {from_u!r} -> {to_u!r}")
    px = val * to_px[from_u]
    return {"value": round(px / to_px[to_u], 6), "from_unit": from_u, "to_unit": to_u, "px_equivalent": px}


_HANDLERS = {
    "programmer": _calc_programmer,
    "ip-subnet": _calc_ip_subnet,
    "ipv6-subnet": _calc_ipv6_subnet,
    "llm-vram": _calc_llm_vram,
    "raid-capacity": _calc_raid_capacity,
    "data-transfer-time": _calc_data_transfer_time,
    "ieee-754": _calc_ieee_754,
    "password-entropy": _calc_password_entropy,
    "cron-expression": _calc_cron_expression,
    "css-unit": _calc_css_unit,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown cs_net calculator: {func_name!r}")
    return handler(params)
