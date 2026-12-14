"""Construction & geometry calculators (9 tools)."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_METAL_DENSITY_KG_M3 = {
    "steel": 7850.0,
    "stainless_steel": 8000.0,
    "aluminum": 2700.0,
    "copper": 8960.0,
    "brass": 8500.0,
    "titanium": 4506.0,
}


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_metal_weight(params: dict[str, Any]) -> dict[str, Any]:
    mat = str(params.get("material", "steel")).strip().lower()
    density = _METAL_DENSITY_KG_M3.get(mat, _f(params, "density_kg_m3", 7850.0))
    vol_m3 = _f(params, "volume_m3", _f(params, "length_m", 1.0) * _f(params, "width_m", 0.1) * _f(params, "thickness_m", 0.01))
    kg = vol_m3 * density
    return {"material": mat, "volume_m3": vol_m3, "weight_kg": round(kg, 4), "weight_lb": round(kg * 2.20462262, 4)}


def _calc_concrete(params: dict[str, Any]) -> dict[str, Any]:
    length = _f(params, "length_m", 5.0)
    width = _f(params, "width_m", 4.0)
    depth = _f(params, "depth_m", 0.15)
    vol = length * width * depth
    bags_25kg = math.ceil((vol * 2400.0) / 25.0)
    return {"volume_m3": round(vol, 4), "volume_yd3": round(vol * 1.3079506, 4), "estimated_25kg_bags": bags_25kg}


def _calc_paint(params: dict[str, Any]) -> dict[str, Any]:
    area_m2 = _f(params, "area_m2", 40.0)
    coats = int(params.get("coats", 2))
    coverage = _f(params, "coverage_m2_per_liter", 10.0)
    liters = (area_m2 * coats) / coverage
    return {"total_area_m2": area_m2 * coats, "liters_needed": round(liters, 3), "gallons_us_needed": round(liters / 3.785411784, 3)}


def _calc_tile(params: dict[str, Any]) -> dict[str, Any]:
    area_m2 = _f(params, "area_m2", 20.0)
    tile_w = _f(params, "tile_width_m", 0.3)
    tile_l = _f(params, "tile_length_m", 0.3)
    waste_pct = _f(params, "waste_percent", 10.0)
    tile_area = tile_w * tile_l
    if tile_area <= 0:
        raise ToolError("Tile dimensions must be > 0.")
    count = math.ceil((area_m2 / tile_area) * (1.0 + waste_pct / 100.0))
    return {"tiles_needed": count, "tile_area_m2": round(tile_area, 6)}


def _calc_stair_stringer(params: dict[str, Any]) -> dict[str, Any]:
    total_rise = _f(params, "total_rise_mm", 2700.0)
    target_riser = _f(params, "target_riser_mm", 180.0)
    tread = _f(params, "tread_depth_mm", 250.0)
    steps = max(1, round(total_rise / target_riser))
    actual_riser = total_rise / steps
    total_run = (steps - 1) * tread
    stringer = math.hypot(total_rise, total_run)
    return {"steps": steps, "riser_mm": round(actual_riser, 2), "total_run_mm": round(total_run, 2), "stringer_length_mm": round(stringer, 2)}


def _calc_roof_pitch(params: dict[str, Any]) -> dict[str, Any]:
    rise = _f(params, "rise", 4.0)
    run = _f(params, "run", 12.0)
    if run <= 0:
        raise ToolError("run must be > 0.")
    pitch_12 = (rise / run) * 12.0
    angle_deg = math.degrees(math.atan2(rise, run))
    return {"pitch_ratio": f"{round(pitch_12, 2)}:12", "angle_deg": round(angle_deg, 3), "grade_pct": round((rise / run) * 100.0, 2)}


def _calc_btu(params: dict[str, Any]) -> dict[str, Any]:
    area_sqft = _f(params, "area_sqft", 300.0)
    height_ft = _f(params, "ceiling_height_ft", 8.0)
    btu = area_sqft * 20.0 * (height_ft / 8.0)
    return {"btu_per_hour": round(btu, 1), "cooling_tons": round(btu / 12000.0, 3), "kw": round(btu * 0.000293071, 3)}


def _calc_area(params: dict[str, Any]) -> dict[str, Any]:
    shape = str(params.get("shape", "rectangle")).strip().lower()
    if shape == "rectangle":
        a = _f(params, "length", 5.0) * _f(params, "width", 3.0)
    elif shape == "circle":
        r = _f(params, "radius", 3.0)
        a = math.pi * r * r
    elif shape == "triangle":
        a = 0.5 * _f(params, "base", 4.0) * _f(params, "height", 3.0)
    else:
        raise ToolError(f"Unsupported shape: {shape!r}")
    return {"shape": shape, "area": round(a, 6)}


def _calc_volume(params: dict[str, Any]) -> dict[str, Any]:
    shape = str(params.get("shape", "box")).strip().lower()
    if shape in ("box", "rectangular_prism"):
        v = _f(params, "length", 2.0) * _f(params, "width", 3.0) * _f(params, "height", 4.0)
    elif shape == "cylinder":
        r = _f(params, "radius", 2.0)
        v = math.pi * r * r * _f(params, "height", 5.0)
    elif shape == "sphere":
        r = _f(params, "radius", 2.0)
        v = (4.0 / 3.0) * math.pi * (r**3)
    else:
        raise ToolError(f"Unsupported 3D shape: {shape!r}")
    return {"shape": shape, "volume": round(v, 6)}


_HANDLERS = {
    "metal-weight": _calc_metal_weight,
    "concrete": _calc_concrete,
    "paint": _calc_paint,
    "tile": _calc_tile,
    "stair-stringer": _calc_stair_stringer,
    "roof-pitch": _calc_roof_pitch,
    "btu": _calc_btu,
    "area": _calc_area,
    "volume": _calc_volume,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown construction calculator: {func_name!r}")
    return handler(params)
