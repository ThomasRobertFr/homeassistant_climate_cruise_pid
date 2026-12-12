"""Config flow for climate_cruise_pid.

One config entry per room. A room belongs to YAML while a block has its
unique_id, and to the UI otherwise (see __init__):
- **Import.** Each `climate:` platform block goes through the import step, which
  creates the entry or replaces its data, and clears any options: YAML wins. The
  entry exists because Home Assistant devices belong to config entries: a bare
  YAML platform has none, and `entity_platform._async_add_entity` then skips
  `device_info` entirely.
- **User.** A room created from a form or by pasting a YAML block. Its block is
  stored in the entry's options (see form.py); __init__ rebuilds the entry's
  data from it at setup.
- **Options.** Edits any room that has no YAML block, the same two ways. A room
  whose block was removed is shown from its stored data until its first save.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

import probatio as vol  # HA's voluptuous (it installs probatio under that name too)

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME, CONF_UNIQUE_ID
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector as sel

from . import form
from .const import CONF_TARGET_ENTITY, DOMAIN

_LOGGER = logging.getLogger(__name__)

CONF_YAML = "config"

_DOCS = "https://www.thomas-robert.fr/ha/climate-cruise-pid/"
# Links of the form step's description (translations can't contain URLs).
_FORM_LINKS = {
    "configuration_url": _DOCS + "configuration/",
    "tuning_url": _DOCS + "tuning/",
}

_NUMBER = sel.NumberSelector(
    sel.NumberSelectorConfig(mode=sel.NumberSelectorMode.BOX, step="any")
)
_SELECTORS = {
    "text": sel.TextSelector(),
    form.CLIMATE: sel.EntitySelector(sel.EntitySelectorConfig(domain="climate")),
    form.SENSOR: sel.EntitySelector(
        sel.EntitySelectorConfig(domain=["sensor", "input_number", "number"])
    ),
    form.ON_OFF: sel.EntitySelector(
        sel.EntitySelectorConfig(domain=["switch", "input_boolean"])
    ),
    form.NUMBER: _NUMBER,
    form.DURATION: sel.DurationSelector(
        sel.DurationSelectorConfig(enable_day=False)
    ),
    form.BOOLEAN: sel.BooleanSelector(),
}


def _fields_schema(fields: dict[str, str], required: tuple[str, ...] = ()) -> dict:
    return {
        (vol.Required(key) if key in required else vol.Optional(key)): _SELECTORS[kind]
        for key, kind in fields.items()
    }


def _form_schema() -> vol.Schema:
    schema = _fields_schema(form.TOP_FIELDS, form.REQUIRED)
    for name, fields in form.SECTIONS.items():
        schema[vol.Required(name)] = section(
            vol.Schema(_fields_schema(fields)),
            {"collapsed": name in form.ADVANCED},
        )
    return vol.Schema(schema)


_YAML_SCHEMA = vol.Schema({vol.Required(CONF_YAML): sel.ObjectSelector()})


def _validate(
    hass: HomeAssistant, block: dict, own_entry_id: str | None
) -> tuple[dict[str, str], dict[str, str], str]:
    """Check a block. Returns the form's errors, their placeholders, and the
    room's name (the schema's default when the block has none)."""
    # Imported here: climate.py pulls in the whole platform.
    from .climate import data_from_block

    try:
        data = data_from_block(block, hass.config.units.temperature_unit)
    except vol.Invalid as err:
        return {"base": "invalid_config"}, {"error": str(err)}, ""

    target = data[CONF_TARGET_ENTITY]
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id != own_entry_id and entry.data.get(CONF_TARGET_ENTITY) == target:
            return {"base": "target_in_use"}, {"room": entry.title}, ""
    return {}, {}, data[CONF_NAME]


class PidClimateConfigFlow(ConfigFlow, domain=DOMAIN):
    """Rooms from YAML (import) and from the UI (user)."""

    # 2: eight_deg_* renamed low_range_*, fan_only/fan_modes dropped, defaults
    # resolved per temperature unit (see __init__.async_migrate_entry).
    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PidClimateOptionsFlow:
        return PidClimateOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Fill in a form, or paste a YAML block."""
        return self.async_show_menu(step_id="user", menu_options=["form", "yaml"])

    async def async_step_form(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        suggested: dict[str, Any] = form.new_form()
        if user_input is not None:
            block = form.block_from_form(user_input)
            errors, placeholders, title = _validate(self.hass, block, None)
            if not errors:
                return await self._async_create(block, title)
            suggested = user_input
        return self.async_show_form(
            step_id="form",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema(), suggested
            ),
            errors=errors,
            description_placeholders={**_FORM_LINKS, **placeholders},
        )

    async def async_step_yaml(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        schema = _YAML_SCHEMA
        if user_input is not None:
            raw = user_input.get(CONF_YAML)
            if not isinstance(raw, dict):
                errors, placeholders = {"base": "invalid_config"}, {
                    "error": "expected a mapping of options"
                }
            else:
                block = form.block_from_yaml(raw, uuid4().hex)
                errors, placeholders, title = _validate(self.hass, block, None)
                if not errors:
                    return await self._async_create(block, title)
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(
            step_id="yaml",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _async_create(self, block: dict, title: str) -> ConfigFlowResult:
        """A UI room: the block goes in the options, the data is derived at setup."""
        block.setdefault(CONF_UNIQUE_ID, uuid4().hex)
        await self.async_set_unique_id(block[CONF_UNIQUE_ID])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=title, data={}, options=block
        )

    async def async_step_import(
        self, import_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Create the entry for a YAML block, or refresh an existing one."""
        unique_id = import_data[CONF_UNIQUE_ID]
        await self.async_set_unique_id(unique_id)

        for entry in self._async_current_entries():
            if entry.unique_id != unique_id:
                continue
            # YAML wins, whatever the room's history: its options (settings made
            # in the UI) are dropped. A wholesale replace, not
            # `_abort_if_unique_id_configured(updates=)`, which merges: a key
            # deleted from YAML has to actually disappear, or dropping
            # `low_range_switch` from a block would silently keep working.
            if entry.data != import_data or entry.options:
                if entry.options:
                    _LOGGER.warning(
                        "%s has a YAML block again: its settings made in the UI "
                        "are replaced by the YAML", entry.title,
                    )
                self.hass.config_entries.async_update_entry(
                    entry, data=import_data, options={}
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                _LOGGER.info("Reloaded %s from YAML", entry.title)
            return self.async_abort(reason="already_configured")

        _LOGGER.debug("Importing new YAML block %s", unique_id)
        return self.async_create_entry(
            title=import_data[CONF_NAME], data=import_data
        )


class PidClimateOptionsFlow(OptionsFlowWithReload):
    """Edit a room that has no YAML block, with the form or as YAML. Saving
    reloads the room."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        # Imported here: __init__ imports this package's platforms lazily too.
        from . import async_yaml_blocks, block_unique_id

        try:
            blocks = await async_yaml_blocks(self.hass)
        except HomeAssistantError as err:
            # Never guess the block is gone: editing here would then be undone,
            # or worse, fight the YAML at the next import.
            _LOGGER.error("Could not read configuration.yaml: %s", err)
            return self.async_abort(reason="yaml_unreadable")
        if any(block_unique_id(b) == self._unique_id for b in blocks):
            return self.async_abort(reason="managed_in_yaml")
        return self.async_show_menu(step_id="init", menu_options=["form", "yaml"])

    @property
    def _block(self) -> dict:
        """The room's block: its options once edited here, else derived from
        the data its YAML block left."""
        if self.config_entry.options:
            return dict(self.config_entry.options)
        from .climate import default_data

        return form.block_from_data(
            dict(self.config_entry.data),
            default_data(self.hass.config.units.temperature_unit),
        )

    @property
    def _unique_id(self) -> str:
        return str(
            self.config_entry.options.get(CONF_UNIQUE_ID)
            or self.config_entry.data.get(CONF_UNIQUE_ID)
            or self.config_entry.unique_id
        )

    async def async_step_form(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        suggested: dict[str, Any] = form.form_from_block(self._block)
        if user_input is not None:
            block = form.block_from_form(user_input)
            block[CONF_UNIQUE_ID] = self._unique_id
            errors, placeholders, title = _validate(
                self.hass, block, self.config_entry.entry_id
            )
            if not errors:
                return self._async_save(block, title)
            suggested = user_input
        return self.async_show_form(
            step_id="form",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema(), suggested
            ),
            errors=errors,
            description_placeholders={**_FORM_LINKS, **placeholders},
        )

    async def async_step_yaml(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        suggested: dict[str, Any] = {CONF_YAML: form.yaml_from_block(self._block)}
        if user_input is not None:
            raw = user_input.get(CONF_YAML)
            if not isinstance(raw, dict):
                errors, placeholders = {"base": "invalid_config"}, {
                    "error": "expected a mapping of options"
                }
            else:
                block = form.block_from_yaml(raw, self._unique_id)
                errors, placeholders, title = _validate(
                    self.hass, block, self.config_entry.entry_id
                )
                if not errors:
                    return self._async_save(block, title)
            suggested = user_input
        return self.async_show_form(
            step_id="yaml",
            data_schema=self.add_suggested_values_to_schema(_YAML_SCHEMA, suggested),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _async_save(self, block: dict, title: str) -> ConfigFlowResult:
        if title != self.config_entry.title:
            self.hass.config_entries.async_update_entry(self.config_entry, title=title)
        return self.async_create_entry(data=block)
