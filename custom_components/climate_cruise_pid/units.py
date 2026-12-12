"""Defaults that depend on the temperature unit Home Assistant is set to.

Everything the integration reads and writes is in Home Assistant's own unit: the
underlying climate entity's attributes and `climate.set_temperature` both are, and
room or outdoor sensors in another unit are converted on the way in. So every
temperature in the YAML is in that unit too, and so are the defaults: a 0.3 °C band
is 0.5 °F, a 17 °C floor is 63 °F, 45 minutes per °C is 25 minutes per °F.

Free of Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

CELSIUS = "°C"
FAHRENHEIT = "°F"

# Stored in the config entry, so switching Home Assistant's unit system changes the
# entry data and reloads the room with the matching defaults.
CONF_TEMPERATURE_UNIT = "temperature_unit"

# Top-level keys. Absolute temperatures and steps.
PLATFORM_DEFAULTS = {
    CELSIUS: {
        "min_temp": 17.0,
        "max_temp": 30.0,
        "target_temp_step": 0.5,
        "command_min": 17.0,
        "command_max": 30.0,
        "command_step": 1.0,
        "low_range_threshold": 17.0,
    },
    FAHRENHEIT: {
        "min_temp": 63.0,
        "max_temp": 86.0,
        "target_temp_step": 1.0,
        "command_min": 63.0,
        "command_max": 86.0,
        "command_step": 1.0,
        "low_range_threshold": 63.0,
    },
}

# Per-mode keys (`heat:` / `cool:`). Temperature differences, plus one duration
# per degree, in seconds.
MODE_DEFAULTS = {
    CELSIUS: {
        "integral_min": -4.0,
        "integral_max": 4.0,
        "ac_modulation_lower_margin": -3.0,
        "ac_modulation_upper_margin": 5.0,
        "integral_hold_release_band": 0.3,
        "auto_off_margin": 0.5,
        "integral_hold_per_degree": 2700.0,
    },
    FAHRENHEIT: {
        "integral_min": -7.0,
        "integral_max": 7.0,
        "ac_modulation_lower_margin": -5.0,
        "ac_modulation_upper_margin": 9.0,
        "integral_hold_release_band": 0.5,
        "auto_off_margin": 1.0,
        "integral_hold_per_degree": 1500.0,
    },
}


def supported_unit(unit: str) -> str:
    """Celsius or Fahrenheit. Anything else (Kelvin) is treated as Celsius."""
    return FAHRENHEIT if unit == FAHRENHEIT else CELSIUS


def apply_defaults(data: dict, unit: str) -> dict:
    """Fill the unit-dependent keys the YAML left out. Returns a new dict."""
    unit = supported_unit(unit)
    out = {**PLATFORM_DEFAULTS[unit], **data, CONF_TEMPERATURE_UNIT: unit}
    for mode in ("heat", "cool"):
        if isinstance(out.get(mode), dict):
            out[mode] = {**MODE_DEFAULTS[unit], **out[mode]}
    return out
