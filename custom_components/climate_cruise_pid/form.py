"""The UI form's layout, and conversions between the form and a YAML-style block.

A room created in the UI is stored as a *block*: the same dict a `climate:` YAML
block holds, without `platform`, and with only the keys the user set. Durations
are `'HH:MM:SS'` strings, as one would write them in YAML. Keeping it sparse lets
unit-dependent defaults follow Home Assistant's unit, and lets the YAML editor
show a block that can be pasted into `climate.yaml` as is.

Free of Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

from typing import Any

# Field kinds. config_flow.py maps each to a selector.
CLIMATE = "climate"
SENSOR = "sensor"
ON_OFF = "on_off"
NUMBER = "number"
DURATION = "duration"
BOOLEAN = "boolean"

# Top-level fields, shown above the sections: the inputs, then the setpoints the
# unit accepts. Name, AC and room sensor are required.
TOP_FIELDS: dict[str, str] = {
    "name": "text",
    "target_entity": CLIMATE,
    "room_sensor": SENSOR,
    "outdoor_sensor": SENSOR,
    "command_min": NUMBER,
    "command_max": NUMBER,
    "command_step": NUMBER,
}
REQUIRED = ("name", "target_entity", "room_sensor")

MODES = ("heat", "cool")
# A mode's on/off checkbox. Form only: a block has a mode when it has its sub-block.
ENABLED = "enabled"

MODE_FIELDS: dict[str, str] = {
    ENABLED: BOOLEAN,
    "kp": NUMBER,
    "ki": NUMBER,
    "offset": NUMBER,
    "ke": NUMBER,
    "eco_offset": NUMBER,
}
MODE_ADVANCED_FIELDS: dict[str, str] = {
    "integral_min": NUMBER,
    "integral_max": NUMBER,
    "ac_modulation_lower_margin": NUMBER,
    "ac_modulation_upper_margin": NUMBER,
    "integral_band": NUMBER,
    "integral_hold_per_degree": DURATION,
    "integral_hold_base": DURATION,
    "integral_hold_max": DURATION,
    "integral_hold_release_band": NUMBER,
    "overheat_protection": BOOLEAN,
    "auto_off": BOOLEAN,
    "auto_off_margin": NUMBER,
}

# Gains used when a mode is enabled without them: the tuning guide's usual
# starting points. Gains are ratios, the same in °C and °F.
DEFAULT_GAINS = {
    "heat": {"kp": 2.0, "ki": 2.0},
    "cool": {"kp": 1.5, "ki": 0.8},
}

# Sections, in display order, with where their fields go in the block: a mode's
# sub-block, or the top level (None).
SECTIONS: dict[str, dict[str, str]] = {
    "heat": MODE_FIELDS,
    "heat_advanced": MODE_ADVANCED_FIELDS,
    "cool": MODE_FIELDS,
    "cool_advanced": MODE_ADVANCED_FIELDS,
    "thermostat": {
        "min_temp": NUMBER,
        "max_temp": NUMBER,
        "target_temp": NUMBER,
        "target_temp_step": NUMBER,
    },
    "hardware": {
        "high_power_switch": ON_OFF,
        "low_range_switch": ON_OFF,
        "low_range_threshold": NUMBER,
        "low_range_settle": DURATION,
        "low_range_excludes_boost": BOOLEAN,
    },
    "timing": {
        "sampling_period": DURATION,
        "max_sample_gap": DURATION,
        "min_setpoint_interval": DURATION,
        "resync_interval": DURATION,
    },
}
SECTION_TARGET: dict[str, str | None] = {
    "heat": "heat",
    "heat_advanced": "heat",
    "cool": "cool",
    "cool_advanced": "cool",
    "thermostat": None,
    "hardware": None,
    "timing": None,
}
# Optional sections, collapsed when the form opens. Only the modes' main settings
# are open.
ADVANCED = tuple(name for name in SECTIONS if name not in MODES)

# Keys of the block that the YAML editor hides: the flow owns them.
HIDDEN_KEYS = ("unique_id",)


def duration_to_text(value: Any) -> str:
    """A DurationSelector dict, or seconds, as `'HH:MM:SS'`."""
    if isinstance(value, dict):
        seconds = (
            float(value.get("days", 0)) * 86400
            + float(value.get("hours", 0)) * 3600
            + float(value.get("minutes", 0)) * 60
            + float(value.get("seconds", 0))
        )
    else:
        seconds = float(value)
    seconds = round(seconds)
    sign = "-" if seconds < 0 else ""
    hours, rest = divmod(abs(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{secs:02d}"


def text_to_duration(value: Any) -> dict[str, int] | None:
    """A YAML-style duration (`'HH:MM:SS'`, `'MM:SS'` or seconds) as a
    DurationSelector dict. None if it can't be read: the field is then left empty
    rather than prefilled with a wrong value."""
    if isinstance(value, dict):
        return {k: int(v) for k, v in value.items()}
    try:
        if isinstance(value, (int, float)):
            seconds = round(value)
        else:
            parts = [float(p) for p in str(value).split(":")]
            if len(parts) > 3:
                return None
            while len(parts) < 3:
                parts.insert(0, 0.0)
            seconds = round(parts[0] * 3600 + parts[1] * 60 + parts[2])
    except (TypeError, ValueError):
        return None
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return {"hours": hours, "minutes": minutes, "seconds": secs}


def _empty(value: Any) -> bool:
    return value is None or value == ""


def _from_fields(values: dict, fields: dict[str, str]) -> dict:
    """Keep what the user set, in YAML form. Booleans default to false everywhere,
    so only a true one is written."""
    out: dict[str, Any] = {}
    for key, kind in fields.items():
        value = values.get(key)
        if _empty(value):
            continue
        if kind == BOOLEAN:
            if value:
                out[key] = True
        elif kind == DURATION:
            out[key] = duration_to_text(value)
        else:
            out[key] = value
    return out


def block_from_form(user_input: dict) -> dict:
    """The form's answer as a sparse block.

    A mode is in the block only when its checkbox is ticked; its gains then fall
    back to DEFAULT_GAINS, and are written out so they show when editing.
    """
    block = _from_fields(user_input, TOP_FIELDS)
    modes: dict[str, dict] = {
        mode: {} for mode in MODES if (user_input.get(mode) or {}).get(ENABLED)
    }
    for name, fields in SECTIONS.items():
        values = _from_fields(user_input.get(name) or {}, fields)
        values.pop(ENABLED, None)
        target = SECTION_TARGET[name]
        if target is None:
            block.update(values)
        elif target in modes:
            modes[target].update(values)
    for mode, values in modes.items():
        block[mode] = {**DEFAULT_GAINS[mode], **values}
    return block


def _to_fields(source: dict, fields: dict[str, str]) -> dict:
    out: dict[str, Any] = {}
    for key, kind in fields.items():
        if key not in source:
            continue
        if kind == DURATION:
            if (duration := text_to_duration(source[key])) is not None:
                out[key] = duration
        else:
            out[key] = source[key]
    return out


def form_from_block(block: dict) -> dict:
    """Suggested values for the form, sections nested, from a stored block.

    A mode the block doesn't have shows unticked, with the default gains, so
    ticking it is enough.
    """
    values = _to_fields(block, TOP_FIELDS)
    for name, fields in SECTIONS.items():
        target = SECTION_TARGET[name]
        if target is None:
            values[name] = _to_fields(block, fields)
            continue
        mode_block = block.get(target)
        if name in MODES:
            values[name] = {
                **DEFAULT_GAINS[name],
                **_to_fields(mode_block or {}, fields),
                ENABLED: mode_block is not None,
            }
        else:
            values[name] = _to_fields(mode_block or {}, fields)
    return values


def new_form() -> dict:
    """Suggested values for a new room: heating on, cooling off."""
    values = form_from_block({})
    values["heat"][ENABLED] = True
    return values


def yaml_from_block(block: dict) -> dict:
    """The block as the YAML editor shows it."""
    return {k: v for k, v in block.items() if k not in HIDDEN_KEYS}


def block_from_yaml(value: dict, unique_id: str) -> dict:
    """What the YAML editor returned, as a block. `platform` is accepted, so a
    block copied from `climate.yaml` can be pasted whole, and the unique_id is
    always the entry's own: changing it would orphan the device, the stored
    integral and the targets."""
    block = {k: v for k, v in value.items() if k != "platform"}
    block["unique_id"] = unique_id
    return block


def _kinds() -> tuple[dict[str, str], dict[str, str]]:
    """Field kinds by key: top level, and inside a mode."""
    top = dict(TOP_FIELDS)
    for name, fields in SECTIONS.items():
        if SECTION_TARGET[name] is None:
            top.update(fields)
    mode = {k: v for k, v in {**MODE_FIELDS, **MODE_ADVANCED_FIELDS}.items() if k != ENABLED}
    return top, mode


# Always written, even when equal to a default, so a block reads as a room.
_KEEP_TOP = ("name", "unique_id", "target_entity", "room_sensor")
_KEEP_MODE = ("kp", "ki")


def block_from_data(data: dict, defaults: dict) -> dict:
    """A sparse block from a room's stored data, for a room the UI takes over
    once its YAML block is gone.

    The data holds every option resolved; `defaults` is the data of a room that
    sets nothing (climate.default_data, same unit). Values equal to their default
    are left out, so the block reads as if typed, and durations go back from
    seconds to `'HH:MM:SS'`.
    """
    top_kinds, mode_kinds = _kinds()

    def keep(source: dict, ref: dict, kinds: dict[str, str], always) -> dict:
        out: dict[str, Any] = {}
        for key, value in source.items():
            if key not in kinds and key not in always:
                continue                     # temperature_unit, retired keys
            if key not in always and key in ref and ref[key] == value:
                continue
            if value is None:
                continue
            out[key] = duration_to_text(value) if kinds.get(key) == DURATION else value
        return out

    block = keep(data, defaults, top_kinds, _KEEP_TOP)
    for mode in MODES:
        if isinstance(data.get(mode), dict):
            block[mode] = keep(data[mode], defaults.get(mode) or {}, mode_kinds, _KEEP_MODE)
    return block
