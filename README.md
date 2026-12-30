# Tuya Blanket Level

Adds a **Level** control (for example 1–20) to Tuya electric blankets that report
their heat level as a number, such as the Beautyrest Wi-Fi blankets sold with the
Secure Comfort app. Home Assistant's own Tuya integration shows their power and
preheat switches, but not their heat level.

This is a stopgap until Home Assistant's Tuya integration adds the control itself.

## How it works

- It reuses the connection of the **Tuya** integration you already set up: no extra
  login, no cloud account, no added libraries.
- It adds one `number` entity per blanket controller, on the blanket's existing Tuya
  device page, for example `number.bedroom_blanket_level`.
- Changing the level sends the `temp_set` command through Tuya. Changes made on the
  controller or in the app show up in Home Assistant.

Because it reads the Tuya integration's internal connection object, a Home Assistant
update can break it. If the Level control becomes unavailable after an update,
check this integration first.

## Install

1. Install the **Tuya** integration and add your blanket in the Smart Life app.
2. Copy `custom_components/tuya_blanket_level` into your Home Assistant
   `custom_components` folder, or add this repository in **Settings → Marketplace →
   Add from link**.
3. Restart Home Assistant.
4. **Settings → Devices & services → Add integration → Tuya Blanket Level**.

## Remove it when Home Assistant supports the level

When a Home Assistant release adds a Level control to Tuya blankets, delete this
integration first, then update. Otherwise both create a control with the same
name, and the new one gets a `_2` suffix.

## Tests

`tests/test_blanket_level.py` runs inside a Home Assistant core checkout, next to the
Tuya integration's tests (see the file's docstring).
