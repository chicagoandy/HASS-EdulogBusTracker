# Edulog Bus Tracker

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)

Track your children's school buses in Home Assistant using your Edulog Parent
Portal account.

Each approved student gets a device with a live location tracker for every bus
they're assigned to, plus settings and diagnostic sensors.

## Installation

Requires Home Assistant 2026.6 or later.

**HACS (recommended)**

Edulog Bus Tracker is in the HACS default store, so no custom repository is
needed.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=chicagoandy&repository=HASS-EdulogBusTracker&category=integration)

1. In HACS, search for **Edulog Bus Tracker**, or use the button above.
2. Select **Download**.
3. Restart Home Assistant.

If you added this repository to HACS as a custom repository before, you can
remove it from **Custom repositories**. Your installation and settings stay as
they are.

**Manual:** copy `custom_components/edulog_bus_tracker` into your Home
Assistant `custom_components` folder and restart.

## Setup

1. Go to **Settings > Devices & services > Add integration**.
2. Choose **Edulog Bus Tracker**.
3. Sign in with your Edulog Parent Portal email and password.

Your password is not saved. Home Assistant keeps only the access tokens and
refreshes them automatically. If they ever expire, Home Assistant asks you to
sign in again.

## What you get

On each student's device:

| Entity | What it does |
| --- | --- |
| **Vehicle 1**, **Vehicle 2**, … | Live bus location (device tracker) |
| **Fast polling radius** | Slider: how close the bus must be to poll every 5 s |
| **Map display radius** | Slider: how close the bus must be to show on the map |
| **\<trip\> fence center** | Center that trip's fences on the pickup or drop-off stop |
| **Any trip active** | On while it's trip time and the bus is reporting its position |
| Diagnostic sensors | Polling state, interval, next poll and telemetry health per bus |

Buses keep their **Vehicle N** number, and renaming an entity or changing its
ID is never undone. A bus that's no longer assigned becomes unavailable but
keeps its history.

## How tracking works

- **When:** a bus is tracked from 30 minutes before its route starts until the
  scheduled drop-off. A late bus stays tracked for up to 30 more minutes, until
  it reaches the drop-off stop.
- **Trip active:** turns on when the bus first reports a live position during
  that time, so it stays off on days without school. Short gaps in reporting
  don't turn it off; the bus going offline does.
- **How often:** every 5 seconds inside the fast polling radius, every 30
  seconds outside it.
- **On the map:** the bus is shown only inside the map display radius.
  Outside it, the tracker shows **Away**.
- **Parked buses:** Edulog marks a bus's position stale a few minutes after
  it stops reporting, as it does once parked, and later marks it offline. The
  tracker keeps showing that position until it is 15 minutes old; its
  `last_fix` attribute says when it was taken.
- **Schedules:** students are refreshed daily and trips hourly. Students in
  different school districts are supported.
- **Errors:** failed requests back off for up to 5 minutes. The last known bus
  position is kept, and **Telemetry health** shows `stale`.
- **Telemetry health:** `healthy` means the bus is reporting its position now.
  When Edulog marks the position stale or the bus offline, the sensor shows
  `stale` or `offline`.

## Geofences

Each trip has two circular fences around one of its stops:

| Fence | Default | Effect |
| --- | --- | --- |
| Fast polling | 1 mile | Poll every 5 s inside, 30 s outside |
| Map display | 3 miles | Show the bus inside, **Away** outside |

**Adjusting the radii**

- **Per student:** move the sliders on the student's device, or add them to a
  dashboard. Range 0.25–10 miles.
- **Defaults:** set them in **Settings > Devices & services > Edulog Bus
  Tracker > Configure**. They apply to every student whose sliders you haven't
  moved.

Changes take effect right away. Siblings on the same bus can use different
radii; the bus polls fast while it's inside any rider's fence.

**Fence center:** trips to school center on the pickup stop, and trips home on
the drop-off stop. Change it with the trip's **fence center** select. A trip
without stop coordinates has no fences: its bus is always shown and polled
every 5 seconds.

## Troubleshooting

To see detailed logs, add this to `configuration.yaml` and restart:

```yaml
logger:
  logs:
    custom_components.edulog_bus_tracker: debug
```

Logs never include student or vehicle IDs, coordinates, or tokens. Still,
avoid posting full Home Assistant logs publicly.

## Privacy and the Edulog API

This integration uses the Edulog Parent Portal API at `platform.edulog.com`.
It isn't a documented public API and may change without notice.

- Treat Home Assistant backups as sensitive: they contain your access tokens.
- Never share passwords, tokens, student IDs, or live locations in issues.

## License

MIT. See [LICENSE](./LICENSE).
