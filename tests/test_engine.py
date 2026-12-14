"""Unit tests for the exact SI conversion engine and metrological integrity gates."""

from __future__ import annotations

import pytest

from toolbox24_mcp import engine


def test_kwh_to_mj_exact():
    res = engine.convert(1.0, "kWh", "MJ")
    assert res.ok
    assert res.value == pytest.approx(3.6, rel=1e-12)
    assert res.value_exact == "3.6"
    assert res.quantity_name == "energy"
    assert res.si_unit == "J"


def test_temperature_celsius_to_kelvin():
    res = engine.convert(100.0, "degC", "K")
    assert res.ok
    assert res.value == pytest.approx(373.15, rel=1e-12)
    assert res.value_exact == "373.15"


def test_temperature_fahrenheit_to_celsius():
    res = engine.convert(32.0, "degF", "degC")
    assert res.ok
    assert res.value == pytest.approx(0.0, abs=1e-12)
    assert res.value_exact == "0"


def test_no_false_zero_small_factors():
    reg = engine.load_registry()
    assert len(reg) >= 70
    for q_key, q_data in reg.items():
        for u_key, u_data in q_data["units"].items():
            f = engine._parse_number(u_data["factor"])
            assert f != 0, f"Zero factor found in {q_key}.{u_key}"


def test_dimensional_mismatch_torque_to_power():
    res = engine.convert(10.0, "N·m", "W")
    assert not res.ok
    assert res.error is not None
    assert "mismatch" in res.error.lower() or "unknown" in res.error.lower()


def test_energy_does_not_contain_newton_meter():
    reg = engine.load_registry()
    assert "newton_meter" not in reg["energy"]["units"]
