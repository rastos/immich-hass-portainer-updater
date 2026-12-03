# Immich Update Tracker

A Home Assistant integration that watches a self-hosted [Immich](https://immich.app)
server for new releases and installs them through a webhook, typically a
**Portainer stack webhook**. You can install from a button, from Settings → Updates,
or from an automation.

Updated for current Home Assistant (tested against 2026.10 and running on 2026.11).

## How it works

- Every poll (default 60 min) it reads the running version
  (`/api/server/version`) and Immich's own release check
  (`/api/server/version-check`). Both are live values, so restarts lose nothing.
- If Immich's release check is off or older than 48 h, it uses the GitHub
  latest release instead.
- Installing POSTs to the webhook, then polls every 30 s until Immich is back
  on the new version and reports the result.
- While Immich restarts, entities keep their last values instead of going
  unavailable, so automations don't fire twice.
- Only one update runs at a time. A failed attempt at a version isn't retried
  for 1 h, so a broken redeploy can't loop.

## Entities

| Entity | |
|---|---|
| `update.immich` | Appears in **Settings → Updates**, with release notes, an Install button and progress. |
| `binary_sensor.immich_update_available` | `on`, `off`, or `unknown`. Attributes include both versions, `source`, `immich_reachable` and `last_update_result`. |
| `sensor.immich_current_version` | Running version. |
| `sensor.immich_latest_version` | Newest release. |
| `button.immich_run_update` | Same as Install. |

When an update finishes, the integration fires the event
`immich_update_tracker_update_finished`. Its `result` is one of `success`,
`redeployed`, `no_change`, `failed` or `timeout`, and it also carries
`from_version`, `to_version` and `message`. A failed update also creates a
notification.

## Setup

1. **Immich API key**: *Account Settings → API Keys*, with the
   `server.versionCheck` permission (or all permissions).
2. **Portainer webhook**: on the Immich stack, enable the stack webhook with
   **re-pull image**. In `.env`, keep `IMMICH_VERSION=release`. A pinned
   version redeploys the same release (result `no_change`). Any
   unauthenticated webhook that redeploys Immich on POST works.
3. **Install**: in Home Assistant, open **Marketplace**, add this repository as
   a custom repository (type *Integration*), install **Immich Update Tracker**,
   then restart.
4. **Add the integration**: *Settings → Devices & services → Add integration →
   Immich Update Tracker*. Enter the Immich URL, API key, webhook URL and
   polling interval. Turn off *Verify SSL* only for a self-signed certificate,
   such as Portainer on `:9443`.

> Immich releases sometimes need manual changes to `docker-compose.yml` or
> `.env`. Read the release notes before you install unattended.

## Automation examples

Notify once when an update appears. `from: "off"` stops it firing again after
a restart:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.immich_update_available
    from: "off"
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      message: "Immich {{ state_attr('binary_sensor.immich_update_available', 'latest_version') }} is available"
```

Install at night and report the result:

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
      message: "Immich update {{ trigger.event.data.result }}: {{ trigger.event.data.from_version }} → {{ trigger.event.data.to_version }}"
```

## Upgrading from 0.1.x

Update through Marketplace and restart. Nothing needs reconfiguring: the
stored settings and entity IDs are kept, and `update.immich` is added.

## Credits

The first version was drafted with Perplexity (GPT-5.4). Version 0.2 was
reviewed, rewritten and tested by **Claude** (Anthropic, Claude Opus 5.5 via
Claude Code).

Tests: `pip install -r requirements_test.txt && pytest`

## License

MIT, see [LICENSE](LICENSE).
