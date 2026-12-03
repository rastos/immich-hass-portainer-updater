from __future__ import annotations

import asyncio
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.immich_update_tracker import coordinator as coordinator_mod
from custom_components.immich_update_tracker.const import (
    DOMAIN,
    EVENT_UPDATE_FINISHED,
    FAST_POLL_INTERVAL,
    RESULT_FAILED,
    RESULT_NO_CHANGE,
    RESULT_REDEPLOYED,
    RESULT_SUCCESS,
)

from .conftest import ENTRY_ID, LEGACY_CONFIG, FakeServers, legacy_entry

LIVE_ENTITIES = {
    "sensor.immich_current_version": f"{ENTRY_ID}_current_version",
    "sensor.immich_latest_version": f"{ENTRY_ID}_latest_version",
    "binary_sensor.immich_update_available": f"{ENTRY_ID}_update_available",
    "button.immich_run_update": f"{ENTRY_ID}_run_update",
}


@pytest.fixture(autouse=True)
def short_press_wait(monkeypatch):
    monkeypatch.setattr(coordinator_mod, "WEBHOOK_PRESS_WAIT_SECONDS", 0.05)


async def _setup(hass: HomeAssistant, entry=None):
    entry = entry or legacy_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _events(hass: HomeAssistant, event_type: str) -> list:
    events = []
    hass.bus.async_listen(event_type, lambda e: events.append(e))
    return events


# --------------------------------------------------------------- compatibility


async def test_legacy_entry_loads_unchanged(hass: HomeAssistant, servers: FakeServers) -> None:
    """A 0.1.x entry loads without migration and keeps its stored values."""
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 1 and entry.minor_version == 1
    assert dict(entry.data) == LEGACY_CONFIG
    assert dict(entry.options) == LEGACY_CONFIG

    registry = er.async_get(hass)
    for entity_id, unique_id in LIVE_ENTITIES.items():
        reg = registry.async_get(entity_id)
        assert reg is not None, entity_id
        assert reg.unique_id == unique_id
    assert hass.states.get("sensor.immich_current_version").state == "2.3.1"
    assert hass.states.get("sensor.immich_latest_version").state == "2.4.0"
    assert hass.states.get("binary_sensor.immich_update_available").state == "on"

    update = hass.states.get("update.immich")
    assert update.state == "on"
    assert update.attributes["installed_version"] == "2.3.1"
    assert update.attributes["latest_version"] == "2.4.0"


async def test_existing_registry_entries_are_reused(hass: HomeAssistant, servers: FakeServers) -> None:
    """Entities already in the registry (and automations using them) survive."""
    entry = legacy_entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for entity_id, unique_id in LIVE_ENTITIES.items():
        domain, object_id = entity_id.split(".")
        registry.async_get_or_create(
            domain, DOMAIN, unique_id, suggested_object_id=object_id, config_entry=entry
        )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ours = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {e.entity_id for e in ours} == set(LIVE_ENTITIES) | {"update.immich"}


async def test_options_win_over_data(hass: HomeAssistant, servers: FakeServers, aioclient_mock) -> None:
    entry = legacy_entry(data={**LEGACY_CONFIG, "immich_api_key": "old"})
    await _setup(hass, entry)
    headers = [h for (_m, url, _d, h) in aioclient_mock.mock_calls if url.path == "/api/server/version-check"]
    assert headers and headers[0]["x-api-key"] == "legacy-key"


# ----------------------------------------------------------- version sources


async def test_stale_immich_check_falls_back_to_github(hass: HomeAssistant, servers: FakeServers) -> None:
    """Immich's admin 'new version check' off -> stale releaseVersion -> GitHub."""
    servers.set_checked_at(dt_util.utcnow() - timedelta(days=10))
    servers.release_version = "v2.3.1"  # stale: equals the running version
    servers.github_tag = "v2.4.0"
    await _setup(hass)

    state = hass.states.get("binary_sensor.immich_update_available")
    assert state.state == "on"
    assert state.attributes["source"] == "github"


async def test_never_checked_and_github_down_is_unknown(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.release_version = None
    servers.set_checked_at(None)
    servers.github_tag = None
    await _setup(hass)
    assert hass.states.get("binary_sensor.immich_update_available").state == "unknown"


async def test_github_cached_during_fast_polling(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.set_checked_at(None)
    entry = await _setup(hass)
    for _ in range(5):
        await entry.runtime_data.async_refresh()
    assert servers.github_calls == 1


# --------------------------------------------------------- outages / restarts


async def test_immich_restart_keeps_entities_available(
    hass: HomeAssistant, servers: FakeServers, freezer: FrozenDateTimeFactory
) -> None:
    """No `on -> unavailable -> on` bounce that would re-fire automations."""
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    changes = []
    hass.bus.async_listen(
        "state_changed",
        lambda e: changes.append(e.data["new_state"].state)
        if e.data["entity_id"] == "binary_sensor.immich_update_available"
        else None,
    )

    servers.immich_down = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get("binary_sensor.immich_update_available")
    assert state.state == "on"
    assert state.attributes["immich_reachable"] is False

    servers.immich_down = False
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert "unavailable" not in changes
    assert "off" not in changes

    # After the grace period an outage does make the entities unavailable.
    servers.immich_down = True
    freezer.tick(timedelta(hours=3))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.immich_update_available").state == "unavailable"


async def test_immich_down_at_startup_retries(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.immich_down = True
    entry = legacy_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


# --------------------------------------------------------------------- auth


async def test_rejected_key_starts_working_reauth(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.version_check_status = 401
    entry = legacy_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == SOURCE_REAUTH
    assert flows[0]["step_id"] == "reauth_confirm"

    servers.version_check_status = 200
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"immich_api_key": "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] == "abort" and result["reason"] == "reauth_successful"
    # Both copies of the key are replaced, everything else untouched.
    assert entry.data["immich_api_key"] == "new-key"
    assert entry.options["immich_api_key"] == "new-key"
    assert entry.options["update_webhook_url"] == LEGACY_CONFIG["update_webhook_url"]
    assert entry.state is ConfigEntryState.LOADED


# --------------------------------------------------------------- update runs


async def _press(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.immich_run_update"}, blocking=True
    )


async def test_update_success_via_button(hass: HomeAssistant, servers: FakeServers) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    finished = _events(hass, EVENT_UPDATE_FINISHED)
    servers.webhook_gate = asyncio.Event()  # Portainer: answers after redeploy

    await _press(hass)
    assert servers.webhook_calls == 1
    assert coordinator.update_in_progress
    assert coordinator.update_interval == FAST_POLL_INTERVAL
    assert hass.states.get("update.immich").attributes["in_progress"] is True
    assert hass.states.get("binary_sensor.immich_update_available").attributes["update_in_progress"] is True

    with pytest.raises(HomeAssistantError, match="already in progress"):
        await _press(hass)
    assert servers.webhook_calls == 1

    # Containers restart...
    servers.immich_down = True
    await coordinator.async_refresh()
    assert hass.states.get("binary_sensor.immich_update_available").state == "on"
    # ...and come back on the new version.
    servers.immich_down = False
    servers.version = "2.4.0"
    servers.webhook_gate.set()
    await hass.async_block_till_done()
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not coordinator.update_in_progress
    assert coordinator.update_interval == timedelta(minutes=60)
    assert [e.data["result"] for e in finished] == [RESULT_SUCCESS]
    assert finished[0].data["to_version"] == "2.4.0"
    assert hass.states.get("binary_sensor.immich_update_available").state == "off"
    assert hass.states.get("update.immich").state == "off"


async def test_update_entity_install(hass: HomeAssistant, servers: FakeServers) -> None:
    await _setup(hass)
    await hass.services.async_call(
        "update", "install", {"entity_id": "update.immich"}, blocking=True
    )
    assert servers.webhook_calls == 1


async def test_webhook_error_is_reported(hass: HomeAssistant, servers: FakeServers) -> None:
    entry = await _setup(hass)
    finished = _events(hass, EVENT_UPDATE_FINISHED)
    servers.webhook_status = 404

    with pytest.raises(HomeAssistantError, match="HTTP 404"):
        await _press(hass)
    await hass.async_block_till_done()
    assert not entry.runtime_data.update_in_progress
    assert [e.data["result"] for e in finished] == [RESULT_FAILED]


async def test_no_change_detected_and_retry_guard(
    hass: HomeAssistant, servers: FakeServers, freezer: FrozenDateTimeFactory
) -> None:
    """Webhook OK but the image tag is pinned: no loop of redeploys."""
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    finished = _events(hass, EVENT_UPDATE_FINISHED)

    await _press(hass)
    await hass.async_block_till_done()
    # Containers restart and come back on the same (pinned) version.
    servers.immich_down = True
    await coordinator.async_refresh()
    servers.immich_down = False
    for _ in range(3):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert [e.data["result"] for e in finished] == [RESULT_NO_CHANGE]
    assert not coordinator.update_in_progress
    assert servers.webhook_calls == 1

    with pytest.raises(HomeAssistantError, match="Not retrying"):
        await _press(hass)
    assert servers.webhook_calls == 1

    freezer.tick(timedelta(hours=1, minutes=1))
    await _press(hass)
    assert servers.webhook_calls == 2


async def test_early_webhook_answer_is_not_no_change(
    hass: HomeAssistant, servers: FakeServers, freezer: FrozenDateTimeFactory
) -> None:
    """A webhook that answers before redeploying must not end the run early."""
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    finished = _events(hass, EVENT_UPDATE_FINISHED)

    await _press(hass)
    for _ in range(5):  # Immich still up on the old version (pulling images)
        freezer.tick(timedelta(seconds=30))
        await coordinator.async_refresh()
    assert coordinator.update_in_progress
    assert finished == []

    servers.version = "2.4.0"  # the redeploy finally lands
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert [e.data["result"] for e in finished] == [RESULT_SUCCESS]


async def test_quiet_no_change_after_ten_minutes(
    hass: HomeAssistant, servers: FakeServers, freezer: FrozenDateTimeFactory
) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    finished = _events(hass, EVENT_UPDATE_FINISHED)

    await _press(hass)
    await coordinator.async_refresh()
    freezer.tick(timedelta(minutes=11))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert [e.data["result"] for e in finished] == [RESULT_NO_CHANGE]


async def test_redeploy_without_known_update(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.release_version = "v2.3.1"
    servers.github_tag = "v2.3.1"
    entry = await _setup(hass)
    finished = _events(hass, EVENT_UPDATE_FINISHED)

    await _press(hass)
    await hass.async_block_till_done()
    await entry.runtime_data.async_refresh()
    assert [e.data["result"] for e in finished] == [RESULT_REDEPLOYED]


async def test_release_notes(hass: HomeAssistant, servers: FakeServers, hass_ws_client) -> None:
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "update/release_notes", "entity_id": "update.immich"})
    result = await client.receive_json()
    assert result["success"], result
    assert "Breaking" in result["result"]


async def test_unload(hass: HomeAssistant, servers: FakeServers) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
