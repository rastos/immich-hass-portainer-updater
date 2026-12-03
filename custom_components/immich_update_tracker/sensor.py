from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ImmichConfigEntry
from .const import ATTR_CURRENT_VERSION, ATTR_LATEST_VERSION, ATTR_SOURCE
from .entity import ImmichBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ImmichConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            ImmichVersionSensor(coordinator, entry, ATTR_CURRENT_VERSION, "Current Version", "mdi:package-up"),
            ImmichVersionSensor(coordinator, entry, ATTR_LATEST_VERSION, "Latest Version", "mdi:tag"),
        ]
    )


class ImmichVersionSensor(ImmichBaseEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, key: str, name: str, icon: str) -> None:
        super().__init__(coordinator, entry)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        # Unique IDs are unchanged since 0.1.x.
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    @property
    def native_value(self):
        return self._data.get(self._key)

    @property
    def extra_state_attributes(self):
        return {ATTR_SOURCE: self._data.get(ATTR_SOURCE)}
