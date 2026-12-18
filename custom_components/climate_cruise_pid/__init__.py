"""Climate Cruise PID: a PI controller that regulates another climate entity.

A room is configured in YAML, under the `climate:` platform key, or in the UI --
see docs/configuration.md. Either way it is one config entry, and the platforms
build the room from `entry.data`. Who owns a room follows one rule: **while a YAML
block has the room's unique_id, YAML; otherwise, the UI.**
- A YAML block is imported into the entry's data, replaced at every import, and
  the entry's options are cleared.
- A room edited in the UI keeps its block in the entry's options, and its data
  is rebuilt from that block at every setup.
- A room whose block was removed keeps running on its data until it is first
  edited in the UI.
"""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config import async_hass_config_yaml
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import CONF_NAME, CONF_PLATFORM, CONF_UNIQUE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .units import CELSIUS, CONF_TEMPERATURE_UNIT

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CLIMATE, Platform.SENSOR, Platform.BUTTON]
DEPENDENT_PLATFORMS = [Platform.SENSOR, Platform.BUTTON]

SERVICE_RELOAD = "reload"

# Configured under `climate:` only; there is no top-level `climate_cruise_pid:` key.
CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Component setup, once: the PID monitor panel (see panel.py)."""
    from .panel import async_setup_panel  # noqa: PLC0415 - keeps aiohttp/frontend out of import time

    async_setup_panel(hass)
    return True


# Version 1 keys renamed in version 2.
_V2_RENAMES = {
    "eight_deg_switch": "low_range_switch",
    "eight_deg_threshold": "low_range_threshold",
    "eight_deg_settle": "low_range_settle",
}


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Bring stored entry data up to date before the room is set up.

    The entity is built from the stored data, and the YAML import that refreshes
    it may land after, so the stored data has to be readable by this version.
    """
    if entry.version > 2:
        return False                    # a downgrade: refuse rather than guess
    if entry.version == 1:
        data = {_V2_RENAMES.get(k, k): v for k, v in entry.data.items()}
        data.pop("fan_only", None)
        data.pop("fan_modes", None)
        # Version 1 only knew Celsius and had every default filled in already.
        data.setdefault(CONF_TEMPERATURE_UNIT, CELSIUS)
        data.setdefault("low_range_excludes_boost", False)
        hass.config_entries.async_update_entry(entry, data=data, version=2)
        _LOGGER.debug("Migrated %s to version 2", entry.title)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one regulated room, from YAML or from the UI."""
    hass.data.setdefault(DOMAIN, {})
    if entry.options:
        _refresh_data_from_options(hass, entry)
    _async_register_reload(hass)
    # Climate first, and awaited on its own: the sensors and buttons read the
    # controller object that the climate platform publishes into hass.data, so
    # setting them all up together would race.
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.CLIMATE])
    await hass.config_entries.async_forward_entry_setups(entry, DEPENDENT_PLATFORMS)
    return True


def _refresh_data_from_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Rebuild a UI room's data from its block, kept in the entry's options.

    The block is the source of truth; the data is derived from it, at every setup,
    so it follows Home Assistant's temperature unit the way a YAML block does on
    re-import. The platforms then read `entry.data` whatever the room's origin.
    """
    # Imported here for the same reason as in _async_reload_yaml.
    from .climate import data_from_block

    try:
        data = data_from_block(
            dict(entry.options), hass.config.units.temperature_unit
        )
    except vol.Invalid as err:
        raise ConfigEntryError(f"Invalid configuration: {err}") from err
    if data != entry.data:
        hass.config_entries.async_update_entry(entry, data=data)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Tear the room down, leaving the underlying AC as it stands."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


def _async_register_reload(hass: HomeAssistant) -> None:
    """Register `climate_cruise_pid.reload`, once, however many rooms there are.

    An admin service, like core's reload services: it re-reads configuration.yaml.
    """
    if hass.services.has_service(DOMAIN, SERVICE_RELOAD):
        return

    async def _handle(call: ServiceCall) -> None:
        await _async_reload_yaml(hass)

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, _handle)


async def async_yaml_blocks(hass: HomeAssistant) -> list[dict]:
    """The climate_cruise_pid blocks of configuration.yaml, as written, read
    through Home Assistant's own loader (includes, secrets and packages resolved).

    Raises HomeAssistantError when the configuration can't be read.
    """
    raw_config = await async_hass_config_yaml(hass)
    return [
        block
        for block in cv.ensure_list(raw_config.get(Platform.CLIMATE.value) or [])
        if isinstance(block, dict) and block.get(CONF_PLATFORM) == DOMAIN
    ]


def block_unique_id(block: dict) -> str:
    """The unique_id a block gives its room: its own, else its name, as the
    import does. Read before validation, so an invalid block still claims it."""
    return str(block.get(CONF_UNIQUE_ID) or block.get(CONF_NAME) or "Climate Cruise PID")


async def _async_reload_yaml(hass: HomeAssistant) -> None:
    """Re-read configuration.yaml and push every block back through import.

    Entries whose data actually changed are updated and reloaded; unchanged ones
    are left alone, so reloading with no edits is a no-op rather than a restart of
    every room.
    """
    # Imported here: climate.py reaches back into this package, so a module-level
    # import would be circular.
    from .climate import PLATFORM_SCHEMA, prepare_import

    try:
        blocks = await async_yaml_blocks(hass)
    except HomeAssistantError as err:
        _LOGGER.error("Could not read configuration.yaml: %s", err)
        return

    seen: set[str] = set()
    for block in blocks:
        seen.add(block_unique_id(block))
        try:
            validated = PLATFORM_SCHEMA(block)
        except vol.Invalid as err:
            _LOGGER.error(
                "Ignoring invalid climate_cruise_pid block %s: %s",
                block.get(CONF_NAME, "<unnamed>"), err,
            )
            continue
        if (data := prepare_import(
            validated, hass.config.units.temperature_unit
        )) is None:
            continue
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_IMPORT}, data=data
        )

    # A room whose block vanished carries on, now managed in the UI. Never
    # deleted: that would throw away its integral and per-mode targets, and a
    # block is as likely to be commented out for five minutes as retired.
    for entry in hass.config_entries.async_entries(DOMAIN):
        if (
            entry.source == SOURCE_IMPORT
            and not entry.options
            and entry.unique_id not in seen
        ):
            _LOGGER.info(
                "%s has no YAML block any more: it keeps its last settings and "
                "can now be edited in the UI (Configure)",
                entry.title,
            )
