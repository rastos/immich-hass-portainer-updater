from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ImmichApiError, ImmichAuthError, ImmichPermissionError, ImmichUpdateClient
from .const import (
    CONF_IMMICH_API_KEY,
    CONF_IMMICH_URL,
    CONF_NAME,
    CONF_POLL_INTERVAL_MINUTES,
    CONF_UPDATE_WEBHOOK_URL,
    CONF_VERIFY_SSL,
    DEFAULT_NAME,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
)
from .helpers import merged_entry_data, normalize_base_url

_LOGGER = logging.getLogger(__name__)


def _valid_url(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise vol.Invalid("invalid_url")
    return value


async def _async_validate(hass: HomeAssistant, user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Normalize and test user input. Returns (cleaned input, errors)."""
    errors: dict[str, str] = {}
    cleaned = dict(user_input)
    try:
        cleaned[CONF_IMMICH_URL] = normalize_base_url(_valid_url(user_input[CONF_IMMICH_URL]))
        cleaned[CONF_UPDATE_WEBHOOK_URL] = _valid_url(user_input[CONF_UPDATE_WEBHOOK_URL])
    except vol.Invalid:
        return cleaned, {"base": "invalid_url"}

    verify_ssl = cleaned.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
    client = ImmichUpdateClient(
        immich_url=cleaned[CONF_IMMICH_URL],
        api_key=cleaned[CONF_IMMICH_API_KEY],
        webhook_url=cleaned[CONF_UPDATE_WEBHOOK_URL],
        session=async_get_clientsession(hass, verify_ssl=verify_ssl),
    )
    try:
        await client.validate()
    except ImmichPermissionError:
        errors["base"] = "missing_permission"
    except ImmichAuthError:
        errors["base"] = "auth"
    except ImmichApiError as err:
        _LOGGER.debug("Validation failed: %s", err)
        errors["base"] = "cannot_connect"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error while validating Immich")
        errors["base"] = "unknown"
    return cleaned, errors


def _build_schema(defaults: Mapping[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME)): str,
            vol.Required(CONF_IMMICH_URL, default=defaults.get(CONF_IMMICH_URL) or ""): str,
            vol.Required(CONF_IMMICH_API_KEY, default=defaults.get(CONF_IMMICH_API_KEY) or ""): str,
            vol.Required(
                CONF_UPDATE_WEBHOOK_URL,
                default=defaults.get(CONF_UPDATE_WEBHOOK_URL) or "",
            ): str,
            vol.Required(
                CONF_POLL_INTERVAL_MINUTES,
                default=defaults.get(CONF_POLL_INTERVAL_MINUTES, DEFAULT_POLL_INTERVAL_MINUTES),
            ): vol.All(vol.Coerce(int), vol.Range(min=5, max=1440)),
            vol.Required(
                CONF_VERIFY_SSL,
                default=defaults.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            ): bool,
        }
    )


class ImmichUpdateTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    # Keep at 1: existing entries are version 1 and need no migration.
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            cleaned, errors = await _async_validate(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(cleaned[CONF_IMMICH_URL])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=cleaned[CONF_NAME], data=cleaned)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_build_schema(), user_input or {}),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            candidate = {**merged_entry_data(entry), CONF_IMMICH_API_KEY: user_input[CONF_IMMICH_API_KEY]}
            _, errors = await _async_validate(self.hass, candidate)
            if not errors:
                new_key = {CONF_IMMICH_API_KEY: user_input[CONF_IMMICH_API_KEY].strip()}
                # The options flow stores every field in options, and options
                # win over data, so the key must be replaced in both.
                options = {**entry.options, **new_key} if CONF_IMMICH_API_KEY in entry.options else entry.options
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates=new_key,
                    options=options,
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_IMMICH_API_KEY): str}),
            description_placeholders={"name": entry.title},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ImmichUpdateTrackerOptionsFlow()


class ImmichUpdateTrackerOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = merged_entry_data(self.config_entry)

        if user_input is not None:
            cleaned, errors = await _async_validate(self.hass, user_input)
            if not errors:
                if cleaned[CONF_IMMICH_URL] != self.config_entry.unique_id:
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, unique_id=cleaned[CONF_IMMICH_URL]
                    )
                return self.async_create_entry(title="", data=cleaned)

        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(user_input or current),
            errors=errors,
        )
