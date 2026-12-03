from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from aiohttp import ClientConnectionError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from homeassistant.util import dt as dt_util

from custom_components.immich_update_tracker.const import DOMAIN

IMMICH_URL = "https://immich.example.test"
WEBHOOK_URL = "https://portainer.example.test/api/stacks/webhooks/0f7e1a2b-aaaa-bbbb-cccc-1234567890ab"
GITHUB_LATEST = "https://api.github.com/repos/immich-app/immich/releases/latest"
ENTRY_ID = "01KPDEHKR38579DHYRNMX20E7V"

# Exactly the shape of the 0.1.x entry stored in a real installation: version
# 1, the five keys in data, and (after the options flow ran once) the same five
# keys in options. No verify_ssl key.
LEGACY_CONFIG = {
    "name": "Immich",
    "immich_url": IMMICH_URL,
    "immich_api_key": "legacy-key",
    "update_webhook_url": WEBHOOK_URL,
    "poll_interval_minutes": 60,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def legacy_entry(**overrides: Any) -> MockConfigEntry:
    kwargs: dict[str, Any] = {
        "domain": DOMAIN,
        "version": 1,
        "minor_version": 1,
        "entry_id": ENTRY_ID,
        "unique_id": IMMICH_URL,
        "title": "Immich",
        "data": dict(LEGACY_CONFIG),
        "options": dict(LEGACY_CONFIG),
    }
    kwargs.update(overrides)
    return MockConfigEntry(**kwargs)


class FakeServers:
    """Immich, GitHub and a Portainer webhook whose state tests can change."""

    def __init__(self, mock: AiohttpClientMocker) -> None:
        self.version = "2.3.1"
        self.release_version: str | None = "v2.4.0"
        self.checked_at: str | None = dt_util.utcnow().isoformat()
        self.immich_down = False
        self.version_check_status = 200
        self.github_tag: str | None = "v2.4.0"
        self.github_calls = 0
        self.webhook_status = 204
        self.webhook_calls = 0
        self.webhook_gate: asyncio.Event | None = None
        self.on_webhook = None

        mock.get(f"{IMMICH_URL}/api/server/version", side_effect=self._version)
        mock.get(f"{IMMICH_URL}/api/server/version-check", side_effect=self._version_check)
        mock.get(GITHUB_LATEST, side_effect=self._github)
        mock.get(
            "https://api.github.com/repos/immich-app/immich/releases/tags/v2.4.0",
            json={"body": "## Highlights\nBreaking: read me"},
        )
        mock.post(WEBHOOK_URL, side_effect=self._webhook)

    def set_checked_at(self, value: datetime | None) -> None:
        self.checked_at = value.isoformat() if value else None

    async def _version(self, method, url, data):
        if self.immich_down:
            return AiohttpClientMockResponse(method, url, exc=ClientConnectionError("down"))
        major, minor, patch = (int(x) for x in self.version.split("."))
        return AiohttpClientMockResponse(
            method,
            url,
            json={"major": major, "minor": minor, "patch": patch, "prerelease": None, "featureLevel": 1},
        )

    async def _version_check(self, method, url, data):
        if self.immich_down:
            return AiohttpClientMockResponse(method, url, exc=ClientConnectionError("down"))
        if self.version_check_status != 200:
            return AiohttpClientMockResponse(method, url, status=self.version_check_status, json={"message": "no"})
        return AiohttpClientMockResponse(
            method,
            url,
            json={"checkedAt": self.checked_at, "releaseVersion": self.release_version},
        )

    async def _github(self, method, url, data):
        self.github_calls += 1
        if self.github_tag is None:
            return AiohttpClientMockResponse(method, url, status=403, json={"message": "rate limited"})
        return AiohttpClientMockResponse(method, url, json={"tag_name": self.github_tag})

    async def _webhook(self, method, url, data):
        self.webhook_calls += 1
        if self.on_webhook:
            self.on_webhook()
        if self.webhook_gate is not None:
            await self.webhook_gate.wait()
        return AiohttpClientMockResponse(method, url, status=self.webhook_status, text="")


@pytest.fixture
def servers(aioclient_mock: AiohttpClientMocker) -> FakeServers:
    return FakeServers(aioclient_mock)
