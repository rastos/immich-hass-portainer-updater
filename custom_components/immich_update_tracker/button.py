from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ImmichConfigEntry
from .entity import ImmichBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ImmichConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([ImmichUpdateButton(entry.runtime_data, entry)])


class ImmichUpdateButton(ImmichBaseEntity, ButtonEntity):
    _attr_name = "Run Update"
    _attr_icon = "mdi:cloud-download-outline"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry)
        # Unique ID unchanged since 0.1.x.
        self._attr_unique_id = f"{entry.entry_id}_run_update"

    async def async_press(self) -> None:
        await self.coordinator.async_trigger_update()
