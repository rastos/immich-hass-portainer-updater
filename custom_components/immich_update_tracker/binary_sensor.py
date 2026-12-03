from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ImmichConfigEntry
from .const import (
    ATTR_CURRENT_VERSION,
    ATTR_IMMICH_REACHABLE,
    ATTR_LAST_SEEN,
    ATTR_LAST_UPDATE_RESULT,
    ATTR_LATEST_VERSION,
    ATTR_RELEASE_CHECKED_AT,
    ATTR_SOURCE,
    ATTR_UPDATE_AVAILABLE,
    ATTR_UPDATE_IN_PROGRESS,
)
from .entity import ImmichBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ImmichConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([ImmichUpdateAvailableBinarySensor(entry.runtime_data, entry)])


class ImmichUpdateAvailableBinarySensor(ImmichBaseEntity, BinarySensorEntity):
    _attr_name = "Update Available"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry)
        # Unique ID unchanged since 0.1.x.
        self._attr_unique_id = f"{entry.entry_id}_{ATTR_UPDATE_AVAILABLE}"

    @property
    def is_on(self) -> bool | None:
        # None (unknown) when no latest version could be determined.
        return self._data.get(ATTR_UPDATE_AVAILABLE)

    @property
    def icon(self) -> str:
        return "mdi:update" if self.is_on else "mdi:check-circle"

    @property
    def extra_state_attributes(self):
        data = self._data
        last = self.coordinator.last_result
        checked_at = data.get(ATTR_RELEASE_CHECKED_AT)
        last_seen = data.get(ATTR_LAST_SEEN)
        return {
            ATTR_CURRENT_VERSION: data.get(ATTR_CURRENT_VERSION),
            ATTR_LATEST_VERSION: data.get(ATTR_LATEST_VERSION),
            ATTR_SOURCE: data.get(ATTR_SOURCE),
            ATTR_RELEASE_CHECKED_AT: checked_at.isoformat() if checked_at else None,
            ATTR_IMMICH_REACHABLE: data.get(ATTR_IMMICH_REACHABLE),
            ATTR_LAST_SEEN: last_seen.isoformat() if last_seen else None,
            ATTR_UPDATE_IN_PROGRESS: self.coordinator.update_in_progress,
            ATTR_LAST_UPDATE_RESULT: last.result if last else None,
        }
