# Tuya Blanket Local

Controls Tuya electric blankets **directly over your home network**, with no cloud in
the path. It was made for the Beautyrest Wi-Fi blankets sold with the Secure Comfort
app (Tuya product `zqa5ujrmha74xtrv`), and it works with Tuya electric blankets
(category `dr`) that use Tuya's local protocol 3.5.

Each blanket controller gets:

| Entity | What it does |
|---|---|
| Power | Turns that side on or off |
| Level | Heat level, for example 1–20 |
| Preheat | Level 20 for one hour (the controller sets the timer to 1 hour). Turning it off leaves the side on, at level 10 |
| Auto-off timer | How long the side stays on before it turns itself off: 1 to 12 hours, in half hours. Like the maker's app, it can only be set while the side is on |

The Secure Comfort controller also gets everything its app offers:

| Entity | What it does |
|---|---|
| Schedules | Turns the controller's two built-in daily schedules on or off. Same as holding the controller's middle button for 5 seconds; the clock icon shows while they're on |
| Schedule 1 level, Schedule 2 level | The heat level of each schedule, 0–20. 0 turns that schedule off |
| Schedule 1 start / end, Schedule 2 start / end | When each schedule runs. A schedule may run past midnight. The two may not overlap (an end time is part of its schedule: end one at 22:59 and start the other at 23:00) |
| Problem | On while the controller reports a fault. Seen with no blanket plugged into the controller |

The schedules run on the controller itself, so they keep working when Home Assistant
is down. Changes made on the controller or in the app show up in Home Assistant within
a second.

### How the extra settings were learned

Tuya's own description of this product lists only power, level, timer and preheat. The
controller reports twelve more values (data points 106–117). Each setting was changed in
the maker's app, one at a time, while watching what the controller reported:

| Data point | Meaning |
|---|---|
| 106, 107, 108, 109, 110 | Schedule 1: level, start hour, start minute, end hour, end minute |
| 111, 112, 113, 114, 115 | Schedule 2: the same |
| 116 | Schedules on |
| 117 | Fault: on with the blanket unplugged from the controller |

Removing a schedule in the app sets only its level to 0; its times stay. A command that
changes just a schedule's level or one of its times is acknowledged by the controller and
then ignored, while the app's changes arrive as a whole schedule. So every change here
sends all five values of that schedule together (0.3.0 sent only the changed part, and its
schedule edits did nothing). The schedules on/off value works on its own. The timer
values are `1_hr`, `1_hr_30_min`, … `11_hr_30_min`, `12_hr`. Tuya's spec also lists
`cancel`, which this integration never sends: it may turn the auto-off safety timer off.
Other Tuya blankets get only the four standard entities, since their extra data points
may mean something else (see `PRODUCT_EXTRA_DPS` in `const.py`).

## How it works

- **Keys:** each controller has a local key, which Tuya's cloud gives to the Smart Life
  app and to Home Assistant's **Tuya** integration. This integration copies the keys from
  the Tuya integration when it starts, and keeps them in its own config entry. They stay
  inside Home Assistant. After that, the blankets keep working when Tuya or the internet is
  down.
- **Finding the controllers:** these controllers don't announce themselves. Like the
  Smart Life app, the integration asks on UDP port 7000, and each controller answers with
  its address. If a controller's address stops working, it asks again.
- **Connection:** one encrypted connection per controller (Tuya protocol 3.5: AES-GCM
  with a per-connection session key), with a heartbeat every 10 seconds. A dropped
  connection shows the controls as unavailable, and comes back by itself.
- **New key:** if a controller is paired again in the Smart Life app, it gets a new key.
  The integration notices that the controller refuses the old one, takes the new key from
  the Tuya integration, and shows a repair notice if Tuya doesn't have it yet.

## Safety of the code

- No cloud calls, no logins and no downloads: `requirements` is empty.
- The Tuya message framing and encryption are a reviewed copy of part of
  [tinytuya](https://github.com/jasonacox/tinytuya) 1.22.1 (MIT), kept in
  `custom_components/tuya_blanket_level/_tinytuya/`. `VENDORED.md` there lists the source
  commit, each file's checksum and the two changes made, including a fix for a fixed
  encryption nonce that the original uses when debug logging is on.
- The connection code (`protocol.py`) is our own, and never logs keys or payloads.
  Diagnostics leave the keys out.

## Install

1. Set up the **Tuya** integration and add your blankets in the Smart Life app.
2. Add this repository in **Settings → Marketplace → Add from link**, or copy
   `custom_components/tuya_blanket_level` into your `custom_components` folder.
3. Restart Home Assistant.
4. **Settings → Devices & services → Add integration → Tuya Blanket Local.**

Home Assistant must be on the same network as the controllers, since the search for them
is a broadcast.

## Upgrading from 0.1 (Tuya Blanket Level)

Version 0.1 only added a cloud level control. After updating and restarting, the same
config entry sets itself up again as the local version:

- The **Level** entities keep their entity ids and history.
- Each controller gets its own device, with local **Power**, **Preheat** and
  **Auto-off timer** entities. The Tuya integration still has its own (cloud) power and
  preheat switches, so the new ones get a `_2` suffix at first.
- To move automations to the local switches without editing them: rename the Tuya
  integration's switches (for example to `..._power_cloud`) and disable them, then rename
  the local ones to the old entity ids.

Keep the Tuya integration installed: it is where a new key comes from after a re-pair.

## Limits

- Protocol 3.5 only. Older Tuya devices (3.1 to 3.4) are not supported.
- The timer's remaining time isn't reported by the controller, so it isn't shown.
- The Problem sensor's meaning comes from one observation (no blanket plugged in); the
  manual's error codes E and E1–E4 may also set it.
- Upgrading from 0.2 adds the new entities by itself; nothing else changes.

## Tests

The tests run inside a Home Assistant core checkout. Link this repository's `tests`
folder into the checkout's `tests/` (for example as `tests/tuya_blanket_local`), link
`custom_components/tuya_blanket_level` into `tests/testing_config/custom_components/`,
install `tinytuya==1.22.1` (used only as a cross-check of the simulated controller), and
run `pytest tests/tuya_blanket_local`.

`tests/fake_blanket.py` is a simulated controller that speaks protocol 3.5. The first
tests check it against the real tinytuya library, so the other tests can rely on it.
