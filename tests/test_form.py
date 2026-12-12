"""Tests for form.py: the UI form <-> YAML-style block conversions."""

import importlib.util
import pathlib

_ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "custom_components").is_dir())
_PATH = _ROOT / "custom_components" / "climate_cruise_pid" / "form.py"
_spec = importlib.util.spec_from_file_location("ccp_form", _PATH)
form = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(form)


def _answer(**overrides):
    """A form answer: every section present, as the frontend sends it."""
    answer = {name: {} for name in form.SECTIONS}
    answer.update(
        name="Living Room",
        target_entity="climate.ac",
        room_sensor="sensor.room",
    )
    answer.update(overrides)
    return answer


def test_durations_round_trip():
    assert form.duration_to_text({"hours": 0, "minutes": 3, "seconds": 0}) == "00:03:00"
    assert form.duration_to_text({"hours": 1, "minutes": 30}) == "01:30:00"
    assert form.duration_to_text(2700) == "00:45:00"
    assert form.text_to_duration("00:45:00") == {"hours": 0, "minutes": 45, "seconds": 0}
    assert form.text_to_duration("05:00") == {"hours": 0, "minutes": 5, "seconds": 0}
    assert form.text_to_duration(90) == {"hours": 0, "minutes": 1, "seconds": 30}
    assert form.text_to_duration("nonsense") is None


def test_sparse_block_from_form():
    block = form.block_from_form(_answer(
        command_min=5,
        heat={"enabled": True, "kp": 2.5, "ki": 1.5},
        heat_advanced={"overheat_protection": False,
                       "integral_hold_max": {"hours": 2, "minutes": 0, "seconds": 0}},
        timing={"sampling_period": {"hours": 0, "minutes": 3, "seconds": 0}},
        hardware={"low_range_excludes_boost": True, "high_power_switch": ""},
    ))
    assert block == {
        "name": "Living Room",
        "target_entity": "climate.ac",
        "room_sensor": "sensor.room",
        "command_min": 5,
        "heat": {"kp": 2.5, "ki": 1.5, "integral_hold_max": "02:00:00"},
        "sampling_period": "00:03:00",
        "low_range_excludes_boost": True,
    }


def test_ticked_mode_gets_default_gains_unticked_is_dropped():
    block = form.block_from_form(_answer(
        heat={"enabled": True, "kp": None},
        cool={"enabled": False, "kp": 3.0},
        cool_advanced={"auto_off": True},
    ))
    assert block["heat"] == {"kp": 2.0, "ki": 2.0}
    assert "cool" not in block
    block = form.block_from_form(_answer(cool={"enabled": True, "ki": 0.5}))
    assert block["cool"] == {"kp": 1.5, "ki": 0.5}
    assert "heat" not in block


def test_new_form_heats_by_default():
    values = form.new_form()
    assert values["heat"] == {"kp": 2.0, "ki": 2.0, "enabled": True}
    assert values["cool"] == {"kp": 1.5, "ki": 0.8, "enabled": False}


def test_form_round_trip():
    block = {
        "name": "Living Room",
        "unique_id": "abc",
        "target_entity": "climate.ac",
        "room_sensor": "sensor.room",
        "command_step": 0.5,
        "min_temp": 15,
        "resync_interval": "00:10:00",
        "heat": {"kp": 2.0, "ki": 1.5, "offset": -2, "auto_off": True,
                 "integral_hold_per_degree": "00:45:00"},
    }
    values = form.form_from_block(block)
    assert values["command_step"] == 0.5
    assert values["thermostat"] == {"min_temp": 15}
    assert values["heat"] == {"kp": 2.0, "ki": 1.5, "offset": -2, "enabled": True}
    assert "offset" not in values["heat_advanced"]
    assert values["cool"]["enabled"] is False
    assert values["timing"] == {
        "resync_interval": {"hours": 0, "minutes": 10, "seconds": 0}
    }
    back = form.block_from_form(values)
    assert back == {k: v for k, v in block.items() if k != "unique_id"}


def test_yaml_editor_hides_and_restores_unique_id():
    block = {"name": "Room", "unique_id": "abc", "heat": {"kp": 1, "ki": 1}}
    shown = form.yaml_from_block(block)
    assert "unique_id" not in shown
    pasted = {"platform": "climate_cruise_pid", "unique_id": "other", **shown}
    assert form.block_from_yaml(pasted, "abc") == block


def test_block_from_data_drops_defaults():
    defaults = {
        "name": "Climate Cruise PID", "unique_id": "Climate Cruise PID",
        "target_entity": "climate.none", "room_sensor": "sensor.none",
        "temperature_unit": "°C", "min_temp": 17.0, "sampling_period": 180.0,
        "heat": {"kp": 0.0, "ki": 0.0, "offset": 0.0, "integral_min": -4.0,
                 "integral_hold_per_degree": 2700.0},
    }
    data = {
        "name": "Bureau", "unique_id": "regul_climate_bureau",
        "target_entity": "climate.ac", "room_sensor": "sensor.room",
        "temperature_unit": "°C", "min_temp": 15.0, "sampling_period": 180.0,
        "heat": {"kp": 2.0, "ki": 2.0, "offset": -1.5, "integral_min": -4.0,
                 "integral_hold_per_degree": 3600.0},
    }
    assert form.block_from_data(data, defaults) == {
        "name": "Bureau", "unique_id": "regul_climate_bureau",
        "target_entity": "climate.ac", "room_sensor": "sensor.room",
        "min_temp": 15.0,
        "heat": {"kp": 2.0, "ki": 2.0, "offset": -1.5,
                 "integral_hold_per_degree": "01:00:00"},
    }
