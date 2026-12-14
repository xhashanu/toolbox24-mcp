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
    if any(c.islower() for c in pwd):
        pool += 26
    if any(c.isupper() for c in pwd):
        pool += 26
    if any(c.isdigit() for c in pwd):
        pool += 10
    if any(not c.isalnum() for c in pwd):
        pool += 32
    entropy = len(pwd) * math.log2(pool) if pwd and pool > 0 else 0.0
    rating = "weak" if entropy < 40 else ("moderate" if entropy < 60 else ("strong" if entropy < 80 else "very_strong"))
    return {"length": len(pwd), "charset_size": pool, "entropy_bits": round(entropy, 2), "strength": rating}


def _calc_cron_expression(params: dict[str, Any]) -> dict[str, Any]:
    expr = str(params.get("expression", "0 9 * * 1-5")).strip()
    parts = expr.split()
    if len(parts) != 5:
        raise ToolError("Standard cron expression must have 5 space-separated fields: min hour dom month dow.")
    names = ["minute", "hour", "day_of_month", "month", "day_of_week"]
    fields = dict(zip(names, parts, strict=True))
    return {"expression": expr, "fields": fields, "valid": True}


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
