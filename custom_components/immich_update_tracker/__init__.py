from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ImmichUpdateClient
from .const import (
    CONF_IMMICH_API_KEY,
    CONF_IMMICH_URL,
    CONF_UPDATE_WEBHOOK_URL,
    CONF_VERIFY_SSL,
)
from .coordinator import ImmichUpdateCoordinator
from .helpers import merged_entry_data

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.UPDATE,
]

type ImmichConfigEntry = ConfigEntry[ImmichUpdateCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: ImmichConfigEntry) -> bool:
    merged = merged_entry_data(entry)

    client = ImmichUpdateClient(
        immich_url=merged[CONF_IMMICH_URL],
        api_key=merged[CONF_IMMICH_API_KEY],
        webhook_url=merged[CONF_UPDATE_WEBHOOK_URL],
        session=async_get_clientsession(hass, verify_ssl=merged[CONF_VERIFY_SSL]),
        public_session=async_get_clientsession(hass),
    )

    coordinator = ImmichUpdateCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ImmichConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: ImmichConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
