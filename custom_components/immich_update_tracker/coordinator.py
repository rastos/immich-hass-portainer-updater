from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ImmichApiError, ImmichAuthError, ImmichUpdateClient, ImmichWebhookError
from .const import (
    ATTR_CURRENT_VERSION,
    ATTR_IMMICH_REACHABLE,
    ATTR_LAST_SEEN,
    ATTR_LATEST_VERSION,
    ATTR_RELEASE_CHECKED_AT,
    ATTR_SOURCE,
    ATTR_UPDATE_AVAILABLE,
    CONF_POLL_INTERVAL_MINUTES,
    DOMAIN,
    EVENT_UPDATE_FINISHED,
    EVENT_UPDATE_STARTED,
    FAST_POLL_INTERVAL,
    GITHUB_CACHE_TTL,
    NO_CHANGE_CONFIRM_POLLS,
    NO_CHANGE_QUIET_PERIOD,
    RESULT_FAILED,
    RESULT_NO_CHANGE,
    RESULT_REDEPLOYED,
    RESULT_SUCCESS,
    RESULT_TIMEOUT,
    RETRY_GUARD,
    SOURCE_GITHUB,
    SOURCE_IMMICH_API,
    SOURCE_IMMICH_API_STALE,
    SOURCE_UNKNOWN,
    UNREACHABLE_GRACE,
    UPDATE_TIMEOUT,
    VERSION_CHECK_STALE_AFTER,
    WEBHOOK_PRESS_WAIT_SECONDS,
    WEBHOOK_TIMEOUT_SECONDS,
)
from .helpers import get_entry_name, is_newer_version, merged_entry_data

_LOGGER = logging.getLogger(__name__)


@dataclass
class UpdateRun:
    """One webhook-triggered update, from press until a result is known."""

    from_version: str | None
    target_version: str | None
    started: datetime
    deadline: datetime
    webhook_task: asyncio.Task | None = None
    webhook_done: bool = False
    webhook_timed_out: bool = False
    webhook_error: str | None = None
    webhook_done_at: datetime | None = None
    unchanged_polls_after_webhook: int = 0
    saw_immich_down: bool = False
    # True while the button press / install call is still waiting for the
    # webhook; an error then goes to the caller instead of a notification.
    press_waiting: bool = True


@dataclass
class UpdateResult:
    result: str
    from_version: str | None
    target_version: str | None
    to_version: str | None
    finished: datetime
    message: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class ImmichUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ImmichUpdateClient,
    ) -> None:
        self.entry = entry
        self.client = client
        self._normal_interval = timedelta(
            minutes=merged_entry_data(entry)[CONF_POLL_INTERVAL_MINUTES]
        )
        self._github_cache: tuple[str | None, datetime] | None = None
        self._last_seen: datetime | None = None
        self.current_run: UpdateRun | None = None
        self.last_result: UpdateResult | None = None

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=self._normal_interval,
        )

    @property
    def device_name(self) -> str:
        return get_entry_name(self.entry)

    @property
    def update_in_progress(self) -> bool:
        return self.current_run is not None

    # ------------------------------------------------------------------ polling

    async def _async_update_data(self) -> dict[str, Any]:
        now = dt_util.utcnow()
        try:
            data = await self._fetch(now)
        except ImmichAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ImmichApiError as err:
            return self._handle_unreachable(err, now)

        self._last_seen = now
        data[ATTR_LAST_SEEN] = now
        self._track_run(data, reachable=True, now=now)
        return data

    def _handle_unreachable(self, err: ImmichApiError, now: datetime) -> dict[str, Any]:
        """Keep the last known versions while Immich restarts.

        Without this every entity turns unavailable while the update restarts
        the containers, and a `to: 'on'` automation fires again afterwards.
        """
        within_grace = self._last_seen is not None and now - self._last_seen < UNREACHABLE_GRACE
        if self.data is None or not (within_grace or self.current_run):
            if self.current_run:
                self._track_run(None, reachable=False, now=now)
            raise UpdateFailed(f"Immich unreachable: {err}") from err

        _LOGGER.debug("Immich unreachable, keeping last known data: %s", err)
        data = {**self.data, ATTR_IMMICH_REACHABLE: False}
        self._track_run(data, reachable=False, now=now)
        return data

    async def _fetch(self, now: datetime) -> dict[str, Any]:
        current_version = await self.client.get_current_version()
        version_check = await self.client.get_version_check()

        latest_version = self.client.extract_latest_version(version_check)
        checked_at = self.client.extract_checked_at(version_check)
        source = SOURCE_IMMICH_API if latest_version else SOURCE_UNKNOWN

        stale = checked_at is None or now - checked_at > VERSION_CHECK_STALE_AFTER
        if not latest_version or stale:
            github_version = await self._github_latest(now)
            if github_version:
                latest_version, source = github_version, SOURCE_GITHUB
            elif latest_version:
                source = SOURCE_IMMICH_API_STALE

        return {
            ATTR_CURRENT_VERSION: current_version,
            ATTR_LATEST_VERSION: latest_version,
            ATTR_UPDATE_AVAILABLE: is_newer_version(latest_version, current_version),
            ATTR_SOURCE: source,
            ATTR_RELEASE_CHECKED_AT: checked_at,
            ATTR_IMMICH_REACHABLE: True,
        }

    async def _github_latest(self, now: datetime) -> str | None:
        if self._github_cache and now - self._github_cache[1] < GITHUB_CACHE_TTL:
            return self._github_cache[0]
        version = await self.client.get_latest_github_release()
        self._github_cache = (version, now)
        return version

    # --------------------------------------------------------------- update run

    async def async_trigger_update(self) -> None:
        """Call the webhook and follow the update until a result is known."""
        if self.current_run is not None:
            raise HomeAssistantError("An Immich update is already in progress")

        now = dt_util.utcnow()
        data = self.data or {}
        current = data.get(ATTR_CURRENT_VERSION)
        target = data.get(ATTR_LATEST_VERSION) if data.get(ATTR_UPDATE_AVAILABLE) else None

        last = self.last_result
        if (
            target
            and last is not None
            and last.target_version == target
            and last.result != RESULT_SUCCESS
            and now - last.finished < RETRY_GUARD
        ):
            retry_at = dt_util.as_local(last.finished + RETRY_GUARD).strftime("%H:%M")
            raise HomeAssistantError(
                f"The last attempt to update Immich to {target} ended with "
                f"'{last.result}'. Not retrying before {retry_at} to avoid a "
                "redeploy loop; check the Portainer stack (re-pull image, "
                "IMMICH_VERSION=release) or reload the integration to retry now."
            )

        run = UpdateRun(
            from_version=current,
            target_version=target,
            started=now,
            deadline=now + UPDATE_TIMEOUT,
        )
        self.current_run = run
        self.update_interval = FAST_POLL_INTERVAL
        self.hass.bus.async_fire(
            EVENT_UPDATE_STARTED,
            {
                "entry_id": self.entry.entry_id,
                "from_version": current,
                "target_version": target,
            },
        )
        self.async_update_listeners()

        run.webhook_task = self.entry.async_create_background_task(
            self.hass, self._async_call_webhook(run), f"{DOMAIN} update webhook"
        )
        # Portainer answers the stack webhook only after the redeploy (image
        # pull included) is done, which can take minutes. Wait briefly so an
        # immediate error (404, TLS, refused) reaches the caller; otherwise
        # keep following the run in the background.
        await asyncio.wait({run.webhook_task}, timeout=WEBHOOK_PRESS_WAIT_SECONDS)
        run.press_waiting = False
        if run.webhook_error and self.current_run is run:
            message = run.webhook_error
            self._finish(RESULT_FAILED, current, dt_util.utcnow(), message)
            raise HomeAssistantError(f"Failed to trigger the update webhook: {message}")
        if self.current_run is run:
            # Refreshing reschedules polling with the fast interval.
            await self.async_request_refresh()

    async def _async_call_webhook(self, run: UpdateRun) -> None:
        try:
            status = await self.client.trigger_update(WEBHOOK_TIMEOUT_SECONDS)
        except ImmichWebhookError as err:
            if err.timed_out:
                _LOGGER.warning("%s; still watching Immich for a version change", err)
                run.webhook_timed_out = True
            else:
                run.webhook_error = str(err)
        else:
            _LOGGER.debug("Update webhook answered HTTP %s", status)
        run.webhook_done = True
        if self.current_run is run and not run.press_waiting:
            await self.async_request_refresh()

    def _track_run(self, data: dict[str, Any] | None, *, reachable: bool, now: datetime) -> None:
        run = self.current_run
        if run is None:
            return
        current = data.get(ATTR_CURRENT_VERSION) if data else None

        if not reachable:
            run.saw_immich_down = True
            if now >= run.deadline:
                self._finish(RESULT_TIMEOUT, current, now, "Immich did not come back in time")
            return

        if run.from_version and current and current != run.from_version:
            self._finish(RESULT_SUCCESS, current, now)
            return

        if run.webhook_error:
            self._finish(RESULT_FAILED, current, now, run.webhook_error)
            return

        if run.webhook_done and not run.webhook_timed_out:
            if run.target_version is None:
                # Nothing newer was known: this was a plain redeploy.
                self._finish(RESULT_REDEPLOYED, current, now)
                return
            run.unchanged_polls_after_webhook += 1
            if run.webhook_done_at is None:
                run.webhook_done_at = now
            # Immich restarted and came back on the old version, or nothing
            # happened at all for a long while after the webhook answered.
            settled = run.saw_immich_down or now - run.webhook_done_at >= NO_CHANGE_QUIET_PERIOD
            if run.unchanged_polls_after_webhook >= NO_CHANGE_CONFIRM_POLLS and settled:
                self._finish(
                    RESULT_NO_CHANGE,
                    current,
                    now,
                    "The webhook succeeded but Immich still runs the old version",
                )
                return

        if now >= run.deadline:
            self._finish(
                RESULT_NO_CHANGE if run.webhook_done else RESULT_TIMEOUT,
                current,
                now,
                "The version did not change before the timeout",
            )

    def _finish(self, result: str, to_version: str | None, now: datetime, message: str = "") -> None:
        run = self.current_run
        if run is None:
            return
        self.current_run = None
        self.update_interval = self._normal_interval
        self.last_result = UpdateResult(
            result=result,
            from_version=run.from_version,
            target_version=run.target_version,
            to_version=to_version,
            finished=now,
            message=message,
        )
        self.hass.bus.async_fire(
            EVENT_UPDATE_FINISHED,
            {
                "entry_id": self.entry.entry_id,
                "result": result,
                "from_version": run.from_version,
                "target_version": run.target_version,
                "to_version": to_version,
                "message": message,
            },
        )
        notification_id = f"{DOMAIN}_{self.entry.entry_id}_update"
        if result in (RESULT_SUCCESS, RESULT_REDEPLOYED):
            _LOGGER.info("Immich update finished (%s): %s -> %s", result, run.from_version, to_version)
            persistent_notification.async_dismiss(self.hass, notification_id)
        else:
            _LOGGER.warning(
                "Immich update to %s finished with '%s': %s",
                run.target_version,
                result,
                message,
            )
            persistent_notification.async_create(
                self.hass,
                (
                    f"Updating Immich from {run.from_version} to "
                    f"{run.target_version or 'the latest image'} ended with "
                    f"**{result}**.\n\n{message}\n\nIf the webhook worked but the "
                    "version did not change, make sure the Portainer stack re-pulls "
                    "images on redeploy and that IMMICH_VERSION is `release`, not a "
                    "pinned version."
                ),
                title=f"{self.device_name}: update {result}",
                notification_id=notification_id,
            )
        self.async_update_listeners()

    async def async_shutdown(self) -> None:
        run = self.current_run
        if run and run.webhook_task and not run.webhook_task.done():
            run.webhook_task.cancel()
        self.current_run = None
        await super().async_shutdown()
