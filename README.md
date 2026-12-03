# Immich Update Tracker

Home Assistant custom integration (HACS) that watches a self-hosted
[Immich](https://immich.app) server for new releases and updates it through a
webhook, typically a **Portainer stack webhook**, from a button, the
`update.install` action, or an automation.

## What it does

- Every poll (default 60 min) it reads the running version from
  `GET /api/server/version` and the newest release from Immich's own release
  check, `GET /api/server/version-check` (`{checkedAt, releaseVersion}`).
- If Immich's release check is missing or older than 48 h (the admin setting
  *Server → New version check* is off), it falls back to the GitHub
  `releases/latest` API (cached for 1 h).
- **No history is needed.** Both values are read live on every poll, and Immich
  stores its release check in its own database, so restarts of Home Assistant or
  Immich lose nothing.
- Pressing **Run Update** (or `update.install`) POSTs to the webhook, then polls
  every 30 s until Immich comes back on a new version, and reports the result.

## Entities

| Entity | Notes |
|---|---|
| `update.immich` | Shows up in **Settings → Updates**, with release notes and an Install button. Shows *in progress* while an update runs. |
| `binary_sensor.immich_update_available` | `on` / `off`, or `unknown` when no latest version could be determined. Attributes: versions, `source`, `release_checked_at`, `immich_reachable`, `update_in_progress`, `last_update_result`. |
| `sensor.immich_current_version` | Running version. |
| `sensor.immich_latest_version` | Newest release. Attribute `source`: `immich_api`, `github`, `immich_api_stale` or `unknown`. |
| `button.immich_run_update` | Calls the webhook and follows the update. |

The entity IDs depend on the configured name (default `Immich`).

### Reliability behavior

- **Restarts don't flap the entities.** While Immich is unreachable (for
  example during the update itself) the last known values are kept for up to
  2 h and the entities stay available with `immich_reachable: false`. After that
  they become unavailable.
- **One update at a time.** A second press while an update runs is rejected.
- **No redeploy loops.** If an attempt at version X ends without the version
  changing (`no_change`, `failed`, `timeout`), another attempt at X is refused
  for 1 h. Reloading the integration clears this guard.
- **Slow webhooks are fine.** Portainer only answers the stack webhook after the
  redeploy (including the image pull) is done. The button waits up to 15 s for
  an immediate error such as 404 or TLS, then follows the update in the
  background for up to 30 min.
- **A rejected API key starts a re-authentication flow** (Settings → Devices &
  services → Reconfigure). Before 0.2 this left the integration broken.

### Events

| Event | Data |
|---|---|
| `immich_update_tracker_update_started` | `entry_id`, `from_version`, `target_version` |
| `immich_update_tracker_update_finished` | `entry_id`, `result` (`success`, `redeployed`, `no_change`, `failed`, `timeout`), `from_version`, `target_version`, `to_version`, `message` |

A failed run also creates a persistent notification.

## Setup

### 1. Immich API key

In Immich: *Account Settings → API Keys → New API Key*. Grant
**`server.versionCheck`** (or all permissions). The integration checks this
permission when you add it.

### 2. Portainer stack webhook

The update works by redeploying the Immich stack with freshly pulled images:

1. In the Immich `.env`, set `IMMICH_VERSION=release` (the default from
   Immich's `docker-compose.yml`). If it is pinned (for example `v2.3.1`), a
   redeploy re-creates the same version and the run ends as `no_change`.
2. In Portainer, open the Immich stack and enable **Create a stack webhook**
   (git-based stacks: *GitOps updates → Webhook*). Make sure redeploying
   **re-pulls the image** ("Re-pull image and redeploy").
3. Copy the webhook URL (`https://<portainer>/api/stacks/webhooks/<uuid>`).

Any webhook that needs no authentication and redeploys Immich on POST works too.

> Immich releases sometimes include breaking changes that need manual edits to
> `docker-compose.yml` or `.env`. Read the release notes (shown on
> `update.immich`) before you let an automation install updates unattended.

### 3. Install

1. HACS → three-dot menu → *Custom repositories* → add this repository, category **Integration**.
2. Install **Immich Update Tracker** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → Immich Update Tracker*.

| Field | |
|---|---|
| Immich URL | e.g. `https://immich.example.com` (a trailing `/api` is stripped) |
| Immich API key | see step 1 |
| Update webhook URL | see step 2 |
| Polling interval | minutes, 5–1440, default 60 |
| Verify SSL | turn off for a self-signed webhook or Immich certificate, such as Portainer on `:9443` |

All fields can be changed later under *Configure*.

## Automation examples

Notify once when an update appears. `from: "off"` keeps it from firing again
when Home Assistant restarts:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.immich_update_available
    from: "off"
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      message: >
        Immich {{ state_attr('binary_sensor.immich_update_available', 'latest_version') }} is available
```

Install automatically at night and report the result:

```yaml
triggers:
  - trigger: time
    at: "03:30:00"
conditions:
  - condition: state
    entity_id: update.immich
    state: "on"
actions:
  - action: update.install
    target:
      entity_id: update.immich
```

```yaml
triggers:
  - trigger: event
    event_type: immich_update_tracker_update_finished
actions:
  - action: notify.mobile_app_phone
    data:
      message: "Immich update: {{ trigger.event.data.result }} ({{ trigger.event.data.from_version }} → {{ trigger.event.data.to_version }})"
```

## Upgrading from 0.1.x

Install the new version over the old one through HACS and restart. There is
nothing to reconfigure:

- the stored config entry (URL, API key, webhook, interval) is read unchanged,
  with no migration;
- the existing entities keep their IDs, so automations and dashboards keep
  working;
- `update.immich` is added, and *Verify SSL* defaults to on.

Behavior changes: `binary_sensor.immich_update_available` is now `unknown`
instead of `off` when the latest version cannot be determined. The button and
binary sensor are no longer marked as config/diagnostic entities, so they
appear on auto-generated dashboards.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

The tests use `pytest-homeassistant-custom-component` (Linux/macOS; CI runs
them on every push).
