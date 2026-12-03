from __future__ import annotations

import asyncio
from datetime import datetime
import logging
from typing import Any

from aiohttp import ClientError, ClientSession

from .helpers import clean_version, normalize_base_url, parse_timestamp

_LOGGER = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com/repos/immich-app/immich"
GITHUB_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "HomeAssistant-ImmichUpdateTracker",
}
REQUEST_TIMEOUT_SECONDS = 15


class ImmichApiError(Exception):
    """Immich could not be reached or answered unexpectedly."""


class ImmichAuthError(ImmichApiError):
    """The API key was rejected (HTTP 401)."""


class ImmichPermissionError(ImmichAuthError):
    """The API key is valid but lacks a permission (HTTP 403)."""


class ImmichWebhookError(Exception):
    """The update webhook failed."""

    def __init__(self, message: str, *, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


class ImmichUpdateClient:
    def __init__(
        self,
        immich_url: str,
        api_key: str,
        webhook_url: str,
        session: ClientSession,
        public_session: ClientSession | None = None,
    ) -> None:
        self.immich_url = normalize_base_url(immich_url)
        self.api_key = (api_key or "").strip()
        self.webhook_url = (webhook_url or "").strip()
        # session: talks to Immich and the webhook (may skip TLS verification).
        # public_session: talks to GitHub (always verifies TLS).
        self.session = session
        self.public_session = public_session or session

    @property
    def _headers(self) -> dict[str, str]:
        return {"Accept": "application/json", "x-api-key": self.api_key}

    async def _get_json(self, path: str) -> Any:
        url = f"{self.immich_url}{path}"
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                async with self.session.get(url, headers=self._headers) as response:
                    if response.status == 401:
                        raise ImmichAuthError(f"API key rejected for {path} (HTTP 401)")
                    if response.status == 403:
                        raise ImmichPermissionError(
                            f"API key lacks permission for {path} (HTTP 403)"
                        )
                    if response.status != 200:
                        text = await response.text()
                        raise ImmichApiError(
                            f"{path} answered HTTP {response.status}: {text[:200]}"
                        )
                    return await response.json(content_type=None)
        except ImmichApiError:
            raise
        except (TimeoutError, ClientError, ValueError) as err:
            raise ImmichApiError(f"Request to {path} failed: {err!r}") from err

    async def validate(self) -> str:
        """Check reachability, the key and the version-check permission."""
        version = await self.get_current_version()
        # /server/version is public in Immich, so it proves nothing about the
        # key; version-check needs a valid key with server.versionCheck.
        await self.get_version_check()
        return version

    async def get_current_version(self) -> str:
        data = await self._get_json("/api/server/version")
        version = self.extract_current_version(data)
        if not version:
            raise ImmichApiError(f"Unexpected /api/server/version payload: {data!r}")
        return version

    async def get_version_check(self) -> dict[str, Any]:
        data = await self._get_json("/api/server/version-check")
        return data if isinstance(data, dict) else {}

    async def _get_github(self, path: str) -> Any:
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                async with self.public_session.get(
                    f"{GITHUB_API}{path}", headers=GITHUB_HEADERS
                ) as response:
                    if response.status != 200:
                        _LOGGER.debug("GitHub %s answered HTTP %s", path, response.status)
                        return None
                    return await response.json(content_type=None)
        except (TimeoutError, ClientError, ValueError) as err:
            _LOGGER.debug("GitHub %s failed: %r", path, err)
            return None

    async def get_latest_github_release(self) -> str | None:
        data = await self._get_github("/releases/latest")
        if not isinstance(data, dict):
            return None
        tag_name = data.get("tag_name")
        return clean_version(tag_name) if isinstance(tag_name, str) else None

    async def get_release_notes(self, version: str) -> str | None:
        data = await self._get_github(f"/releases/tags/v{version}")
        if not isinstance(data, dict):
            return None
        body = data.get("body")
        return body if isinstance(body, str) else None

    async def trigger_update(self, timeout: float) -> int:
        """POST the webhook; returns the HTTP status on success."""
        payload = {"source": "home_assistant", "integration": "immich_update_tracker"}
        try:
            async with asyncio.timeout(timeout):
                async with self.session.post(self.webhook_url, json=payload) as response:
                    if 200 <= response.status < 300:
                        return response.status
                    text = await response.text()
                    raise ImmichWebhookError(
                        f"Webhook answered HTTP {response.status}: {text[:300]}"
                    )
        except TimeoutError as err:
            raise ImmichWebhookError(
                f"Webhook did not answer within {int(timeout)} s", timed_out=True
            ) from err
        except ClientError as err:
            raise ImmichWebhookError(f"Webhook request failed: {err!r}") from err

    @staticmethod
    def extract_current_version(data: Any) -> str | None:
        if not isinstance(data, dict):
            return None
        if all(key in data for key in ("major", "minor", "patch")):
            return f"{data['major']}.{data['minor']}.{data['patch']}"
        for key in ("version", "currentVersion", "current_version"):
            value = data.get(key)
            if isinstance(value, str):
                return clean_version(value)
        return None

    @staticmethod
    def extract_latest_version(data: Any) -> str | None:
        """Immich's version-check payload is {checkedAt, releaseVersion}."""
        if not isinstance(data, dict):
            return None
        value = data.get("releaseVersion")
        return clean_version(value) if isinstance(value, str) else None

    @staticmethod
    def extract_checked_at(data: Any) -> datetime | None:
        if not isinstance(data, dict):
            return None
        return parse_timestamp(data.get("checkedAt"))
