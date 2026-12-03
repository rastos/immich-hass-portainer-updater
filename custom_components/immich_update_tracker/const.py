from __future__ import annotations

from datetime import timedelta

DOMAIN = "immich_update_tracker"

# Config entry keys. These are stored in existing installations (both in
# entry.data and entry.options) and must never be renamed.
CONF_NAME = "name"
CONF_IMMICH_URL = "immich_url"
CONF_IMMICH_API_KEY = "immich_api_key"
CONF_UPDATE_WEBHOOK_URL = "update_webhook_url"
CONF_POLL_INTERVAL_MINUTES = "poll_interval_minutes"
# Added in 0.2.0. Absent from older entries, which then use the default.
CONF_VERIFY_SSL = "verify_ssl"

DEFAULT_NAME = "Immich"
DEFAULT_POLL_INTERVAL_MINUTES = 60
DEFAULT_VERIFY_SSL = True

ATTR_CURRENT_VERSION = "current_version"
ATTR_LATEST_VERSION = "latest_version"
ATTR_UPDATE_AVAILABLE = "update_available"
ATTR_SOURCE = "source"
ATTR_RELEASE_CHECKED_AT = "release_checked_at"
ATTR_IMMICH_REACHABLE = "immich_reachable"
ATTR_LAST_SEEN = "last_seen"
ATTR_UPDATE_IN_PROGRESS = "update_in_progress"
ATTR_LAST_UPDATE_RESULT = "last_update_result"

SOURCE_IMMICH_API = "immich_api"
SOURCE_IMMICH_API_STALE = "immich_api_stale"
SOURCE_GITHUB = "github"
SOURCE_UNKNOWN = "unknown"

# Immich refreshes its own release check hourly; older than this means the
# admin setting "new version check" is off (or the check keeps failing).
VERSION_CHECK_STALE_AFTER = timedelta(hours=48)
# The GitHub fallback is cached so fast polling never hits the rate limit.
GITHUB_CACHE_TTL = timedelta(hours=1)
# While Immich is unreachable (e.g. restarting during an update) the last
# known data is kept this long instead of making every entity unavailable.
UNREACHABLE_GRACE = timedelta(hours=2)

# Update run tuning.
FAST_POLL_INTERVAL = timedelta(seconds=30)
UPDATE_TIMEOUT = timedelta(minutes=30)
WEBHOOK_PRESS_WAIT_SECONDS = 15
WEBHOOK_TIMEOUT_SECONDS = 20 * 60
# After the webhook returned and Immich is back on the old version for this
# many consecutive polls, the run is declared "no_change".
NO_CHANGE_CONFIRM_POLLS = 3
# If Immich never went down, wait this long after the webhook answered before
# declaring "no_change" (covers webhooks that answer before redeploying).
NO_CHANGE_QUIET_PERIOD = timedelta(minutes=10)
# A failed attempt at the same target version blocks automatic retries this
# long, so a broken redeploy cannot loop.
RETRY_GUARD = timedelta(hours=1)

RESULT_SUCCESS = "success"
RESULT_REDEPLOYED = "redeployed"
RESULT_NO_CHANGE = "no_change"
RESULT_FAILED = "failed"
RESULT_TIMEOUT = "timeout"

EVENT_UPDATE_STARTED = f"{DOMAIN}_update_started"
EVENT_UPDATE_FINISHED = f"{DOMAIN}_update_finished"
