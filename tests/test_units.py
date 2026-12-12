"""Tests for units.py: the defaults follow Home Assistant's temperature unit."""

from __future__ import annotations

import sys
from pathlib import Path

# Bare top-level import, like test_pid.py: the package __init__ needs Home Assistant.
_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "custom_components").is_dir())
sys.path.insert(0, str(_ROOT / "custom_components" / "climate_cruise_pid"))

import units  # noqa: E402


def test_celsius_defaults_fill_only_missing_keys():
    data = units.apply_defaults(
        {"command_min": 5.0, "heat": {"kp": 2.0, "integral_max": 3.0}}, "°C"
    )
    assert data["command_min"] == 5.0                 # given: kept
    assert data["command_max"] == 30.0                # missing: default
    assert data["low_range_threshold"] == 17.0
    assert data["heat"]["integral_max"] == 3.0
    assert data["heat"]["integral_min"] == -4.0
    assert data["heat"]["integral_hold_per_degree"] == 2700.0
    assert "cool" not in data                         # modes are never invented
    assert data[units.CONF_TEMPERATURE_UNIT] == "°C"


def test_fahrenheit_defaults():
    data = units.apply_defaults({"cool": {"kp": 2.0}}, "°F")
    assert data["command_min"] == 63.0
    assert data["max_temp"] == 86.0
    assert data["target_temp_step"] == 1.0
    assert data["cool"]["integral_hold_release_band"] == 0.5
    assert data["cool"]["integral_hold_per_degree"] == 1500.0
    assert data[units.CONF_TEMPERATURE_UNIT] == "°F"


def test_defaults_are_consistent_between_units():
    # Every key has a default in both units, so neither can raise a KeyError later.
    for table in (units.PLATFORM_DEFAULTS, units.MODE_DEFAULTS):
        assert set(table[units.CELSIUS]) == set(table[units.FAHRENHEIT])


def test_unknown_unit_is_celsius():
    assert units.apply_defaults({}, "K")[units.CONF_TEMPERATURE_UNIT] == "°C"


def test_input_is_not_mutated():
    raw = {"heat": {"kp": 1.0}}
    units.apply_defaults(raw, "°C")
    assert raw == {"heat": {"kp": 1.0}}
