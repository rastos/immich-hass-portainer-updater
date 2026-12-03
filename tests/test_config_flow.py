from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant

from custom_components.immich_update_tracker.const import DOMAIN

from .conftest import IMMICH_URL, LEGACY_CONFIG, WEBHOOK_URL, FakeServers, legacy_entry

USER_INPUT = {
    "name": "Immich",
    "immich_url": f"{IMMICH_URL}/api/",
    "immich_api_key": "key",
    "update_webhook_url": WEBHOOK_URL,
    "poll_interval_minutes": 30,
    "verify_ssl": False,
}


async def test_user_flow_creates_entry(hass: HomeAssistant, servers: FakeServers) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["immich_url"] == IMMICH_URL  # "/api/" stripped
    assert result["data"]["verify_ssl"] is False
    assert result["result"].unique_id == IMMICH_URL


async def test_user_flow_missing_permission(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.version_check_status = 403
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "missing_permission"}


async def test_user_flow_bad_key(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.version_check_status = 401
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "auth"}


async def test_user_flow_unreachable(hass: HomeAssistant, servers: FakeServers) -> None:
    servers.immich_down = True
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_invalid_url(hass: HomeAssistant, servers: FakeServers) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "update_webhook_url": "not a url"}
    )
    assert result["errors"] == {"base": "invalid_url"}


async def test_user_flow_duplicate(hass: HomeAssistant, servers: FakeServers) -> None:
    legacy_entry().add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] == "abort" and result["reason"] == "already_configured"


async def test_options_flow_prefills_stored_values(hass: HomeAssistant, servers: FakeServers) -> None:
    entry = legacy_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    defaults = {
        str(key): key.default() for key in result["data_schema"].schema if hasattr(key, "default")
    }
    for key, value in LEGACY_CONFIG.items():
        assert defaults[key] == value
    assert defaults["verify_ssl"] is True  # absent in old entries -> default

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**LEGACY_CONFIG, "verify_ssl": False}
    )
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert entry.options["verify_ssl"] is False
    assert entry.options["update_webhook_url"] == WEBHOOK_URL
    assert entry.unique_id == IMMICH_URL
