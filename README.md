# Firmware Update Queue

A Home Assistant custom integration that installs device firmware updates
**one at a time**, optionally at a **scheduled date and time**, and
**carries on after a restart**.

Built for slow Zigbee OTA updates (Zigbee2MQTT, ZHA) where running several
at once makes all of them slower, but it works with any `update` entity
that can be installed.

## What it does

- **Pick from only what is pending.** The Configure dialog shows a
  checklist of update entities that have an update waiting right now, with
  installed and latest versions. Nothing else is listed.
- **One at a time.** Starts an update, waits for it to finish, pauses
  briefly, then starts the next.
- **Scheduling.** Give a start date and time (for example overnight), or
  leave it empty to start right away.
- **Restart safe.** The queue is stored on disk. After a restart it
  continues with what is left. If a device was mid-update, it waits for
  that update instead of starting it again.
- **Results.** A notification when the queue is done, and a sensor
  (`sensor.firmware_update_queue`) with status, queue and history.

## Install with HACS

1. HACS > three-dot menu > **Custom repositories**.
2. Add this repository's URL, type **Integration**.
3. Find **Firmware Update Queue** in HACS, download it, restart Home Assistant.
4. Settings > Devices & services > **Add integration** > Firmware Update Queue.

## Install by hand

Copy `custom_components/firmware_update_queue` into `/config/custom_components/`,
restart, then add the integration as in step 4.

## Use

Settings > Devices & services > Firmware Update Queue > **Configure**:

| Menu item | What it does |
| --- | --- |
| Add pending updates to the queue | Checklist of waiting updates, plus optional start time |
| Remove items from the queue | Take items out, or clear everything |
| Change the start time | Set or clear the schedule |
| Pause / Resume | Stop after the current device, or continue |
| Settings | Timeout per device, pause between devices, firmware-only filter |

## Dashboard

You do not need the integrations page for day-to-day use. The integration
adds these entities, which work on any dashboard:

| Entity | Purpose |
| --- | --- |
| `sensor.firmware_update_queue` | Number queued; attributes `status`, `queue`, `current`, `history` |
| `sensor.firmware_update_queue_progress` | Percent done of the update that is installing; attribute `remaining` is the estimated time left |
| `datetime.firmware_update_queue_start_time` | Start date and time. Setting it releases a held queue |
| `button.firmware_update_queue_start_now` | Start immediately |
| `button.firmware_update_queue_add_all_pending` | Queue every waiting update (held until started) |
| `button.firmware_update_queue_clear` | Empty the queue |
| `switch.firmware_update_queue_paused` | Pause or resume |

`examples/dashboard_popup.yaml` is a ready-made pop-up (bubble-card and
auto-entities) that lists only waiting updates. Tap one to queue it, tap a
queued one to remove it, then press Start now or set a start time.

Tap actions use `firmware_update_queue.toggle` with `hold: true`. Hold
means: if the queue was empty and has no start time, it waits until you
press Start now or set a time, so the first tap does not start an update
while you are still picking.

## Order

Updates run in the order they were picked, except Home Assistant's own
updates, which always go last: Supervisor, then Core, then Operating
System. Core and OS updates restart Home Assistant; the queue resumes
afterwards.

## Actions

For automations and dashboards: `firmware_update_queue.add` (with
`entity_id`, `all_pending`, `start_at`), `remove`, `clear`, `schedule`,
`pause`, `resume`, `toggle`, `start_now`.

Example: queue everything pending for 1 am.

```yaml
action: firmware_update_queue.add
data:
  all_pending: true
  start_at: "2026-12-12 01:00:00"
```

## Notes

- An update that is already installing cannot be stopped.
- "Device firmware only" (off by default) hides Home Assistant core, add-on
  and HACS updates from the Configure checklist.
- Skipped updates are not listed, because Home Assistant no longer reports
  them as pending.
