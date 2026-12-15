"""Layered user configuration, category packs, and scope hint formatting."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

GLOBAL_APP_DIR = "toolbox24-mcp"
GLOBAL_CONFIG_FILENAME = "config.json"
PROJECT_CONFIG_FILENAME = ".toolbox24-mcp.json"

MAX_SCOPE_HINT_CHARS = 175

GROUP_ORDER: tuple[str, ...] = (
    "mechanics_metrology",
    "thermodynamics_heat",
    "fluid_dynamics_rheology",
    "electromagnetism_circuits",
    "optics_acoustics",
    "nuclear_dosimetry",
    "chemical_engineering",
    "geoscience_geodesy",
    "computing_information",
)

GROUP_SHORT_LABELS: dict[str, str] = {
    "mechanics_metrology": "Mech",
    "thermodynamics_heat": "Thermo",
    "fluid_dynamics_rheology": "Fluid",
    "electromagnetism_circuits": "EM",
    "optics_acoustics": "Optics",
    "nuclear_dosimetry": "Nuclear",
    "chemical_engineering": "Chem",
    "geoscience_geodesy": "Geo",
    "computing_information": "Comp",
}

# Exact 93 category slugs and their super_group from toolbox24/app/includes/tools_categories.php
CATEGORY_TO_GROUP: dict[str, str] = {
    # mechanics_metrology (17)
    "length": "mechanics_metrology",
    "weight": "mechanics_metrology",
    "area": "mechanics_metrology",
    "volume": "mechanics_metrology",
    "volume-dry": "mechanics_metrology",
    "volume-lumber": "mechanics_metrology",
    "speed": "mechanics_metrology",
    "acceleration": "mechanics_metrology",
    "acceleration-angular": "mechanics_metrology",
    "velocity-angular": "mechanics_metrology",
    "force": "mechanics_metrology",
    "torque": "mechanics_metrology",
    "moment-of-inertia": "mechanics_metrology",
    "pressure": "mechanics_metrology",
    "density": "mechanics_metrology",
    "specific-volume": "mechanics_metrology",
    "power": "mechanics_metrology",
    # thermodynamics_heat (11)
    "temperature": "thermodynamics_heat",
    "temperature-interval": "thermodynamics_heat",
    "thermal-conductivity": "thermodynamics_heat",
    "thermal-resistance": "thermodynamics_heat",
    "thermal-expansion": "thermodynamics_heat",
    "specific-heat-capacity": "thermodynamics_heat",
    "heat-density": "thermodynamics_heat",
    "heat-flux-density": "thermodynamics_heat",
    "heat-transfer-coefficient": "thermodynamics_heat",
    "fuel-efficiency-mass": "thermodynamics_heat",
    "fuel-efficiency-volume": "thermodynamics_heat",
    # fluid_dynamics_rheology (11)
    "flow": "fluid_dynamics_rheology",
    "flow-mass": "fluid_dynamics_rheology",
    "mass-flux-density": "fluid_dynamics_rheology",
    "viscosity-dynamic": "fluid_dynamics_rheology",
    "viscosity-kinematic": "fluid_dynamics_rheology",
    "surface-tension": "fluid_dynamics_rheology",
    "moisture-vapor-permeance": "fluid_dynamics_rheology",
    "moisture-vapor-permeability": "fluid_dynamics_rheology",
    "pressure-gradient": "fluid_dynamics_rheology",
    "fuel-economy": "fluid_dynamics_rheology",
    "fuel-consumption": "fluid_dynamics_rheology",
    # electromagnetism_circuits (20)
    "current": "electromagnetism_circuits",
    "charge": "electromagnetism_circuits",
    "electric-potential": "electromagnetism_circuits",
    "electric-resistance": "electromagnetism_circuits",
    "electric-conductance": "electromagnetism_circuits",
    "electric-resistivity": "electromagnetism_circuits",
    "electric-conductivity": "electromagnetism_circuits",
    "electrostatic-capacitance": "electromagnetism_circuits",
    "inductance": "electromagnetism_circuits",
    "electric-field-strength": "electromagnetism_circuits",
    "linear-charge-density": "electromagnetism_circuits",
    "surface-charge-density": "electromagnetism_circuits",
    "volume-charge-density": "electromagnetism_circuits",
    "linear-current-density": "electromagnetism_circuits",
    "surface-current-density": "electromagnetism_circuits",
    "magnetic-flux": "electromagnetism_circuits",
    "magnetic-flux-density": "electromagnetism_circuits",
    "magnetic-field-strength": "electromagnetism_circuits",
    "magnetic-permeability": "electromagnetism_circuits",
    "magnetomotive-force": "electromagnetism_circuits",
    # optics_acoustics (6)
    "frequency": "optics_acoustics",
    "sound": "optics_acoustics",
    "luminous-intensity": "optics_acoustics",
    "luminance": "optics_acoustics",
    "illumination": "optics_acoustics",
    "digital-image-resolution": "optics_acoustics",
    # nuclear_dosimetry (5)
    "radiation-absorbed-dose": "nuclear_dosimetry",
    "radiation-equivalent-dose": "nuclear_dosimetry",
    "radiation-dose-rate": "nuclear_dosimetry",
    "radiation-activity": "nuclear_dosimetry",
    "radiation-exposure": "nuclear_dosimetry",
    # chemical_engineering (5)
    "concentration-molar": "chemical_engineering",
    "concentration-solution": "chemical_engineering",
    "flow-molar": "chemical_engineering",
    "specific-fuel-consumption": "chemical_engineering",
    "energy": "chemical_engineering",
    # geoscience_geodesy (3)
    "geological-permeability": "geoscience_geodesy",
    "angle": "geoscience_geodesy",
    "time": "geoscience_geodesy",
    # computing_information (15)
    "data": "computing_information",
    "data-transfer": "computing_information",
    "typography": "computing_information",
    "prefix": "computing_information",
    "currency": "computing_information",
    "numbers": "computing_information",
    "color": "computing_information",
    "text": "computing_information",
    "checker": "computing_information",
    "encoding": "computing_information",
    "generator": "computing_information",
    "developer": "computing_information",
    "image": "computing_information",
    "calculators": "computing_information",
    "misc": "computing_information",
}

ALL_CATEGORY_SLUGS: frozenset[str] = frozenset(CATEGORY_TO_GROUP.keys())

PACKS: dict[str, list[str]] = {
    "everyday_starter": [
        "length",
        "weight",
        "temperature",
        "area",
        "volume",
        "speed",
        "time",
        "pressure",
        "energy",
        "power",
        "data",
        "currency",
    ],
    "developer_infra": [
        "data",
        "data-transfer",
        "numbers",
        "prefix",
        "time",
        "frequency",
        "developer",
        "encoding",
        "generator",
        "checker",
        "text",
        "calculators",
    ],
    "design_media": [
        "color",
        "typography",
        "digital-image-resolution",
        "image",
        "luminance",
        "luminous-intensity",
        "illumination",
        "length",
        "area",
        "angle",
        "sound",
    ],
    "finance_commerce": [
        "currency",
        "calculators",
        "time",
        "data",
        "weight",
        "volume",
        "length",
        "area",
        "text",
        "misc",
    ],
    "engineering_physics": [
        "length",
        "weight",
        "area",
        "volume",
        "speed",
        "acceleration",
        "force",
        "torque",
        "moment-of-inertia",
        "pressure",
        "density",
        "power",
        "energy",
        "temperature",
        "temperature-interval",
        "thermal-conductivity",
        "thermal-resistance",
        "thermal-expansion",
        "specific-heat-capacity",
        "flow",
        "flow-mass",
        "viscosity-dynamic",
        "viscosity-kinematic",
        "current",
        "charge",
        "electric-potential",
        "electric-resistance",
        "electric-conductance",
        "electrostatic-capacitance",
        "inductance",
        "frequency",
        "angle",
        "calculators",
    ],
    "logistics_travel": [
        "length",
        "weight",
        "volume",
        "volume-dry",
        "volume-lumber",
        "area",
        "speed",
        "time",
        "temperature",
        "fuel-economy",
        "fuel-consumption",
        "currency",
        "pressure",
        "flow",
    ],
    "lab_scientific": [
        "length",
        "weight",
        "volume",
        "temperature",
        "temperature-interval",
        "pressure",
        "energy",
        "density",
        "specific-volume",
        "concentration-molar",
        "concentration-solution",
        "flow-molar",
        "viscosity-dynamic",
        "viscosity-kinematic",
        "surface-tension",
        "frequency",
        "radiation-activity",
        "radiation-exposure",
        "radiation-absorbed-dose",
        "radiation-equivalent-dose",
        "radiation-dose-rate",
        "prefix",
        "calculators",
    ],
}


@dataclass(frozen=True)
class ActiveConfig:
    """Resolved active category scope and route policy."""

    active_categories: frozenset[str]
    all_categories: bool
    inactive_pair_mode: Literal["hub_fallback", "strict"] = "hub_fallback"
    source: str = "default:all_categories"


def get_global_config_path() -> Path:
    """Return the platform-standard path for persistent user configuration."""
    if os.name == "nt" or sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return Path(appdata) / GLOBAL_APP_DIR / GLOBAL_CONFIG_FILENAME
        return Path.home() / "AppData" / "Roaming" / GLOBAL_APP_DIR / GLOBAL_CONFIG_FILENAME

    xdg_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg_home:
        return Path(xdg_home) / GLOBAL_APP_DIR / GLOBAL_CONFIG_FILENAME
    return Path.home() / ".config" / GLOBAL_APP_DIR / GLOBAL_CONFIG_FILENAME


def get_project_config_path(cwd: Path | None = None) -> Path:
    """Return the per-project configuration override path in cwd."""
    base = cwd if cwd is not None else Path.cwd()
    return base / PROJECT_CONFIG_FILENAME


def _normalize_slug(token: str) -> str:
    return token.strip().lower().replace("_", "-").replace(" ", "-")


def _expand_category_tokens(
    raw_tokens: Iterable[str],
    known: frozenset[str],
) -> tuple[frozenset[str], bool]:
    """Expand category tokens, supporting '*', 'all', and pack names."""
    cats: set[str] = set()
    is_all = False

    for item in raw_tokens:
        for part in str(item).split(","):
            cleaned = part.strip()
            if not cleaned:
                continue
            low = cleaned.lower()
            if low in ("*", "all"):
                is_all = True
                cats.update(known)
                continue
            pack_key = low.removeprefix("pack:").replace("-", "_")
            if pack_key in PACKS:
                cats.update(PACKS[pack_key])
                continue
            cats.add(_normalize_slug(cleaned))

    if known and cats >= known:
        is_all = True
    return frozenset(cats), is_all


def _read_json_config(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _extract_pair_mode(
    *configs: dict[str, Any] | None,
) -> Literal["hub_fallback", "strict"]:
    for cfg in configs:
        if not cfg:
            continue
        raw = cfg.get("inactive_pair_mode")
        if raw in ("hub_fallback", "strict"):
            return raw
    return "hub_fallback"


def _extract_from_file_config(
    cfg: dict[str, Any],
    known: frozenset[str],
) -> tuple[frozenset[str], bool] | None:
    if cfg.get("all_categories") is True:
        return known, True

    raw_list = cfg.get("active_categories")
    if raw_list is None:
        raw_list = cfg.get("categories")
    if isinstance(raw_list, str):
        return _expand_category_tokens([raw_list], known)
    if isinstance(raw_list, list):
        return _expand_category_tokens([str(x) for x in raw_list], known)
    return None


def resolve_config(
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    header_categories: str | None = None,
    all_known_categories: Iterable[str] | None = None,
) -> ActiveConfig:
    """Resolve active categories following strict layered precedence.

    Precedence:
      1. ``header_categories`` (``X-Toolbox24-Categories`` HTTP header)
      2. ``cli_categories`` / ``all_categories`` CLI flags
      3. ``.toolbox24-mcp.json`` in current working directory
      4. Global ``config.json``
      5. ``everyday_starter`` built-in pack
    """
    known = (
        frozenset(_normalize_slug(c) for c in all_known_categories if str(c).strip())
        if all_known_categories is not None
        else ALL_CATEGORY_SLUGS
    )

    project_path = get_project_config_path()
    global_path = get_global_config_path()
    project_cfg = _read_json_config(project_path)
    global_cfg = _read_json_config(global_path)
    pair_mode = _extract_pair_mode(project_cfg, global_cfg)

    # 1. HTTP header override (highest precedence)
    if header_categories is not None and header_categories.strip():
        cats, is_all = _expand_category_tokens([header_categories], known)
        return ActiveConfig(
            active_categories=cats,
            all_categories=is_all,
            inactive_pair_mode=pair_mode,
            source="header:X-Toolbox24-Categories",
        )

    # 2. CLI flags
    if all_categories:
        return ActiveConfig(
            active_categories=known,
            all_categories=True,
            inactive_pair_mode=pair_mode,
            source="cli:--all-categories",
        )
    if cli_categories is not None and len(cli_categories) > 0:
        cats, is_all = _expand_category_tokens(cli_categories, known)
        if cats:
            return ActiveConfig(
                active_categories=cats,
                all_categories=is_all,
                inactive_pair_mode=pair_mode,
                source="cli:--categories",
            )

    # 3. Project .toolbox24-mcp.json
    if project_cfg is not None:
        extracted = _extract_from_file_config(project_cfg, known)
        if extracted is not None:
            cats, is_all = extracted
            return ActiveConfig(
                active_categories=cats,
                all_categories=is_all,
                inactive_pair_mode=pair_mode,
                source=f"project:{project_path}",
            )

    # 4. Global config.json
    if global_cfg is not None:
        extracted = _extract_from_file_config(global_cfg, known)
        if extracted is not None:
            cats, is_all = extracted
            return ActiveConfig(
                active_categories=cats,
                all_categories=is_all,
                inactive_pair_mode=pair_mode,
                source=f"global:{global_path}",
            )

    # 5. Default: all 93 categories active (full 140k+ catalog exposed out of the box)
    return ActiveConfig(
        active_categories=known,
        all_categories=True,
        inactive_pair_mode=pair_mode,
        source="default:all_categories",
    )


def reset_global_config(
    all_known_categories: Iterable[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
) -> Path:
    """Persist full 93-category scope to global config.json."""
    known = (
        frozenset(_normalize_slug(c) for c in all_known_categories if str(c).strip())
        if all_known_categories is not None
        else ALL_CATEGORY_SLUGS
    )
    return save_global_config(
        sorted(known),
        inactive_pair_mode=inactive_pair_mode,
        all_categories=True,
    )


def save_global_config(
    active_categories: Iterable[str],
    inactive_pair_mode: str = "hub_fallback",
    all_categories: bool = False,
) -> Path:
    """Atomically write global config.json via a sibling temp file and os.replace."""
    mode: Literal["hub_fallback", "strict"] = (
        "strict" if inactive_pair_mode == "strict" else "hub_fallback"
    )
    cleaned = sorted({_normalize_slug(str(c)) for c in active_categories if str(c).strip()})
    payload = {
        "active_categories": cleaned,
        "all_categories": bool(all_categories),
        "inactive_pair_mode": mode,
    }

    target = get_global_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".config-",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

    return target


def _truncate_cleanly(prefix: str, items: list[str], max_len: int = MAX_SCOPE_HINT_CHARS) -> str:
    if not items:
        res = f"{prefix}none"
        return res if len(res) <= max_len else res[: max_len - 3] + "..."

    full = prefix + ", ".join(items)
    if len(full) <= max_len:
        return full

    selected: list[str] = []
    for item in items:
        candidate_list = ", ".join([*selected, item])
        if len(prefix) + len(candidate_list) + len(", ...") <= max_len:
            selected.append(item)
        else:
            break

    if selected:
        return f"{prefix}{', '.join(selected)}, ..."

    hard = prefix + items[0]
    if len(hard) <= max_len:
        return hard
    return hard[: max_len - 3] + "..."


def format_active_scope_hint(
    active_cats: set[str] | frozenset[str],
    all_categories_meta: list[dict[str, Any]],
) -> str:
    """Format a compact scope hint string strictly capped at <= 320 characters.

    - <= 20 active: ``Active (N): slug1, slug2, ...``
    - > 20 active: ``Active (N/93): Mech(17), Thermo(11), ...``
    """
    normalized_active = sorted({_normalize_slug(c) for c in active_cats if str(c).strip()})
    count = len(normalized_active)

    if count <= 20:
        return _truncate_cleanly(f"Active ({count}): ", normalized_active)

    slug_to_group: dict[str, str] = dict(CATEGORY_TO_GROUP)
    for row in all_categories_meta:
        slug = row.get("slug")
        group = row.get("discipline_group")
        if isinstance(slug, str) and isinstance(group, str) and slug and group:
            slug_to_group[_normalize_slug(slug)] = group

    group_counts: dict[str, int] = {}
    for slug in normalized_active:
        grp = slug_to_group.get(slug, "computing_information")
        group_counts[grp] = group_counts.get(grp, 0) + 1

    parts: list[str] = []
    seen_groups: set[str] = set()
    for grp in GROUP_ORDER:
        c = group_counts.get(grp, 0)
        if c > 0:
            label = GROUP_SHORT_LABELS.get(grp, grp)
            parts.append(f"{label}({c})")
            seen_groups.add(grp)

    for grp in sorted(group_counts):
        if grp not in seen_groups and group_counts[grp] > 0:
            label = GROUP_SHORT_LABELS.get(grp, grp)
            parts.append(f"{label}({group_counts[grp]})")

    total = len(all_categories_meta) if all_categories_meta else max(len(ALL_CATEGORY_SLUGS), count)
    return _truncate_cleanly(f"Active ({count}/{total}): ", parts)
