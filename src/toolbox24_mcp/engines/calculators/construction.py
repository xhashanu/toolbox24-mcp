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
    if isinstance(raw, bool):
        raise ToolError(f"Parameter {key!r} must be numeric, got boolean.")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"Parameter {key!r} must be a finite number; got {raw!r}.") from exc
    if not math.isfinite(val):
        raise ToolError(f"Parameter {key!r} must be finite.")
    return val


def _calc_metal_weight(params: dict[str, Any]) -> dict[str, Any]:
    mat = str(params.get("material", "steel")).strip().lower()
    density = _METAL_DENSITY_KG_M3.get(mat, _f(params, "density_kg_m3", 7850.0))
    vol_m3 = _f(params, "volume_m3", _f(params, "length_m", 1.0) * _f(params, "width_m", 0.1) * _f(params, "thickness_m", 0.01))
    if density <= 0 or vol_m3 < 0:
        raise ToolError("density_kg_m3 must be > 0 and volume_m3 must be >= 0.")
    kg = vol_m3 * density
    return {"material": mat, "volume_m3": vol_m3, "weight_kg": round(kg, 4), "weight_lb": round(kg * 2.20462262, 4)}


def _calc_concrete(params: dict[str, Any]) -> dict[str, Any]:
    length = _f(params, "length_m", 5.0)
    width = _f(params, "width_m", 4.0)
    depth = _f(params, "depth_m", 0.15)
    if length <= 0 or width <= 0 or depth <= 0:
        raise ToolError("length_m, width_m, and depth_m must be > 0.")
    vol = length * width * depth
    bags_25kg = math.ceil((vol * 2400.0) / 25.0)
    return {"volume_m3": round(vol, 4), "volume_yd3": round(vol * 1.3079506, 4), "estimated_25kg_bags": bags_25kg}


def _calc_paint(params: dict[str, Any]) -> dict[str, Any]:
    area_m2 = _f(params, "area_m2", 40.0)
    coats = int(params.get("coats", 2))
    coverage = _f(params, "coverage_m2_per_liter", 10.0)
    if area_m2 < 0 or coats < 1 or coverage <= 0:
        raise ToolError("area_m2 must be >= 0, coats >= 1, and coverage_m2_per_liter > 0.")
    liters = (area_m2 * coats) / coverage
    return {"total_area_m2": area_m2 * coats, "liters_needed": round(liters, 3), "gallons_us_needed": round(liters / 3.785411784, 3)}


def _calc_tile(params: dict[str, Any]) -> dict[str, Any]:
    area_m2 = _f(params, "area_m2", 20.0)
    tile_w = _f(params, "tile_width_m", 0.3)
    tile_l = _f(params, "tile_length_m", 0.3)
    waste_pct = _f(params, "waste_percent", 10.0)
    tile_area = tile_w * tile_l
    if area_m2 < 0 or tile_w <= 0 or tile_l <= 0 or waste_pct < 0:
        raise ToolError("area_m2 >= 0, tile dimensions > 0, and waste_percent >= 0 required.")
    count = math.ceil((area_m2 / tile_area) * (1.0 + waste_pct / 100.0))
    return {"tiles_needed": count, "tile_area_m2": round(tile_area, 6)}


def _calc_stair_stringer(params: dict[str, Any]) -> dict[str, Any]:
    total_rise = _f(params, "total_rise_mm", 2700.0)
    target_riser = _f(params, "target_riser_mm", 180.0)
    tread = _f(params, "tread_depth_mm", 250.0)
    if total_rise <= 0 or target_riser <= 0 or tread <= 0:
        raise ToolError("total_rise_mm, target_riser_mm, and tread_depth_mm must be > 0.")
    steps = max(1, round(total_rise / target_riser))
    actual_riser = total_rise / steps
    total_run = (steps - 1) * tread
    stringer = math.hypot(total_rise, total_run)
    return {"steps": steps, "riser_mm": round(actual_riser, 2), "total_run_mm": round(total_run, 2), "stringer_length_mm": round(stringer, 2)}


def _calc_roof_pitch(params: dict[str, Any]) -> dict[str, Any]:
    rise = _f(params, "rise", 4.0)
    run = _f(params, "run", 12.0)
    if rise < 0 or run <= 0:
        raise ToolError("rise must be >= 0 and run must be > 0.")
    pitch_12 = (rise / run) * 12.0
    angle_deg = math.degrees(math.atan2(rise, run))
    return {"pitch_ratio": f"{round(pitch_12, 2)}:12", "angle_deg": round(angle_deg, 3), "grade_pct": round((rise / run) * 100.0, 2)}


def _calc_btu(params: dict[str, Any]) -> dict[str, Any]:
    area_sqft = _f(params, "area_sqft", 300.0)
    height_ft = _f(params, "ceiling_height_ft", 8.0)
    if area_sqft <= 0 or height_ft <= 0:
        raise ToolError("area_sqft and ceiling_height_ft must be > 0.")
    btu = area_sqft * 20.0 * (height_ft / 8.0)
    return {"btu_per_hour": round(btu, 1), "cooling_tons": round(btu / 12000.0, 3), "kw": round(btu * 0.000293071, 3)}


def _calc_area(params: dict[str, Any]) -> dict[str, Any]:
    shape = str(params.get("shape", "rectangle")).strip().lower()
    perimeter: float | None = None
    if shape == "rectangle":
        l, w = _f(params, "length", 5.0), _f(params, "width", 3.0)
        if l <= 0 or w <= 0:
            raise ToolError("length and width must be > 0.")
        a = l * w
        perimeter = 2.0 * (l + w)
    elif shape == "square":
        s = _f(params, "side", _f(params, "length", 4.0))
        if s <= 0:
            raise ToolError("side must be > 0.")
        a = s * s
        perimeter = 4.0 * s
    elif shape == "circle":
        r = _f(params, "radius", 3.0)
        if r <= 0:
            raise ToolError("radius must be > 0.")
        a = math.pi * r * r
        perimeter = 2.0 * math.pi * r
    elif shape == "triangle":
        b, h = _f(params, "base", 4.0), _f(params, "height", 3.0)
        if b <= 0 or h <= 0:
            raise ToolError("base and height must be > 0.")
        a = 0.5 * b * h
    elif shape == "trapezoid":
        b1 = _f(params, "base", _f(params, "a", 4.0))
        b2 = _f(params, "base_2", _f(params, "b", 6.0))
        h = _f(params, "height", 3.0)
        if b1 <= 0 or b2 <= 0 or h <= 0:
            raise ToolError("bases and height must be > 0.")
        a = 0.5 * (b1 + b2) * h
    elif shape == "ellipse":
        ra = _f(params, "semi_major", _f(params, "radius", 4.0))
        rb = _f(params, "semi_minor", _f(params, "width", 3.0))
        if ra <= 0 or rb <= 0:
            raise ToolError("semi-axes must be > 0.")
        a = math.pi * ra * rb
        h_ramanujan = ((ra - rb) / (ra + rb)) ** 2
        perimeter = math.pi * (ra + rb) * (1.0 + (3.0 * h_ramanujan) / (10.0 + math.sqrt(4.0 - 3.0 * h_ramanujan)))
    elif shape == "sector":
        r = _f(params, "radius", 3.0)
        ang = _f(params, "angle_deg", 90.0)
        if r <= 0 or not (0.0 < ang <= 360.0):
            raise ToolError("radius must be > 0 and angle_deg in (0, 360].")
        rad = math.radians(ang)
        a = 0.5 * r * r * rad
        perimeter = 2.0 * r + r * rad
    elif shape in ("parallelogram", "rhombus"):
        b = _f(params, "base", _f(params, "length", 5.0))
        h = _f(params, "height", 3.0)
        if b <= 0 or h <= 0:
            raise ToolError("base and height must be > 0.")
        a = b * h
        if shape == "rhombus":
            perimeter = 4.0 * b
    else:
        raise ToolError(f"Unsupported shape: {shape!r}")
    out: dict[str, Any] = {"shape": shape, "area": round(a, 6)}
    if perimeter is not None:
        out["perimeter"] = round(perimeter, 6)
    return out


def _calc_volume(params: dict[str, Any]) -> dict[str, Any]:
    shape = str(params.get("shape", "box")).strip().lower()
    sa: float | None = None
    if shape == "cube":
        s = _f(params, "side", _f(params, "length", 2.0))
        if s <= 0:
            raise ToolError("side must be > 0.")
        v = s**3
        sa = 6.0 * s * s
    elif shape in ("box", "rectangular_prism"):
        l, w, h = _f(params, "length", 2.0), _f(params, "width", 3.0), _f(params, "height", 4.0)
        if l <= 0 or w <= 0 or h <= 0:
            raise ToolError("length, width, and height must be > 0.")
        v = l * w * h
        sa = 2.0 * (l * w + w * h + h * l)
    elif shape == "cylinder":
        r, h = _f(params, "radius", 2.0), _f(params, "height", 5.0)
        if r <= 0 or h <= 0:
            raise ToolError("radius and height must be > 0.")
        v = math.pi * r * r * h
        sa = 2.0 * math.pi * r * (r + h)
    elif shape == "cone":
        r, h = _f(params, "radius", 2.0), _f(params, "height", 5.0)
        if r <= 0 or h <= 0:
            raise ToolError("radius and height must be > 0.")
        v = (1.0 / 3.0) * math.pi * r * r * h
        sa = math.pi * r * (r + math.hypot(r, h))
    elif shape == "sphere":
        r = _f(params, "radius", 2.0)
        if r <= 0:
            raise ToolError("radius must be > 0.")
        v = (4.0 / 3.0) * math.pi * (r**3)
        sa = 4.0 * math.pi * r * r
    elif shape == "pyramid":
        l, w, h = _f(params, "length", 3.0), _f(params, "width", 3.0), _f(params, "height", 4.0)
        if l <= 0 or w <= 0 or h <= 0:
            raise ToolError("length, width, and height must be > 0.")
        v = (1.0 / 3.0) * l * w * h
        sa = l * w + l * math.hypot(w / 2.0, h) + w * math.hypot(l / 2.0, h)
    elif shape == "ellipsoid":
        ra = _f(params, "length", 2.0)
        rb = _f(params, "width", 3.0)
        rc = _f(params, "height", 4.0)
        if ra <= 0 or rb <= 0 or rc <= 0:
            raise ToolError("ellipsoid semi-axes must be > 0.")
        v = (4.0 / 3.0) * math.pi * ra * rb * rc
    elif shape == "torus":
        R = _f(params, "major_radius", _f(params, "length", 5.0))
        r = _f(params, "radius", 1.5)
        if R <= 0 or r <= 0 or r > R:
            raise ToolError("torus requires major_radius >= radius > 0.")
        v = 2.0 * (math.pi**2) * R * (r**2)
        sa = 4.0 * (math.pi**2) * R * r
    else:
        raise ToolError(f"Unsupported 3D shape: {shape!r}")
    out: dict[str, Any] = {"shape": shape, "volume": round(v, 6)}
    if sa is not None:
        out["surface_area"] = round(sa, 6)
    return out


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
