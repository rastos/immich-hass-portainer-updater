from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ImmichConfigEntry
from .const import ATTR_CURRENT_VERSION, ATTR_LATEST_VERSION
from .entity import ImmichBaseEntity

RELEASE_URL = "https://github.com/immich-app/immich/releases/tag/v{version}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ImmichConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([ImmichServerUpdateEntity(entry.runtime_data, entry)])


class ImmichServerUpdateEntity(ImmichBaseEntity, UpdateEntity):
    """Shows Immich under Settings -> Updates and installs via the webhook."""

    _attr_name = None
    _attr_title = "Immich"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_update"

    @property
    def installed_version(self) -> str | None:
        return self._data.get(ATTR_CURRENT_VERSION)

    @property
    def latest_version(self) -> str | None:
        return self._data.get(ATTR_LATEST_VERSION)

    @property
    def in_progress(self) -> bool:
        return self.coordinator.update_in_progress

    @property
    def release_url(self) -> str | None:
        latest = self.latest_version
        return RELEASE_URL.format(version=latest) if latest else None

    async def async_release_notes(self) -> str | None:
        latest = self.latest_version
        if not latest:
            return None
        return await self.coordinator.client.get_release_notes(latest)

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        await self.coordinator.async_trigger_update()
