from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_IMMICH_URL, DOMAIN
from .coordinator import ImmichUpdateCoordinator
from .helpers import get_entry_name, get_entry_value


class ImmichBaseEntity(CoordinatorEntity[ImmichUpdateCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: ImmichUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=get_entry_name(entry),
            manufacturer="Immich",
            model="Update Tracker",
            configuration_url=get_entry_value(entry, CONF_IMMICH_URL),
        )

    @property
    def _data(self) -> dict[str, Any]:
        return self.coordinator.data or {}
