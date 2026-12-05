# Myko+ Home Assistant Integration

A custom Home Assistant integration for controlling Myko+ smart devices through the Myko cloud API.

This integration currently allows you to:
- Control Myko+ lights (bulbs)
- Control supported Myko+ portable AC units
- Turn Myko+ smart plugs (`PLUG` and `PLUG_EM`) on and off
- Adjust brightness, color temperature, RGB color, and effects
- Set HVAC mode, target temperature, fan speed, swing, and sleep mode for supported ACs
- Keep device states in sync with the cloud

## Features

- Cloud-based communication with Myko+ services
- Support for light entities (brightness, color temperature, RGB, effects)
- Support for climate entities (and sleep mode switch entities) for supported portable AC devices
- Support for smart plug switch entities, including online/offline availability
- Power, energy, voltage, and current sensors for `PLUG_EM` devices when numeric readings are exposed by the API
- Token handling with automatic refresh
- Config Flow support (UI-based setup)

## Installation

### HACS (recommended)
1. Add this repository as a custom repository in HACS
2. Install the integration
3. Restart Home Assistant

### Manual
Copy the `custom_components/myko_plus` folder into your Home Assistant `config` directory.

## Configuration

After installation:
1. Go to **Settings → Devices & Services**
2. Click **Add Integration**
3. Search for **Myko+**
4. Enter your Myko account credentials

## Status

⚠️ This is my first Home Assistant integration and it is still under active development.

Lights, supported portable AC devices, and smart plugs are supported. Energy-monitoring readings depend on the fields returned by the device; missing readings remain unknown. Sensor units and values should be checked against the mobile app for your model.

Some parts of the API are based on reverse engineering and may change over time. Expect bugs and potential breaking changes.

## Notes

Alarm hub support on the development branch is experimental and disabled by
default. It is not part of the published v0.1.4 release. Home/Away arming and
PIN-protected disarming are inferred from Myko+ 3.2.1 and tested on a simulated
alarm, not physical hardware. The test build also includes read-only contact,
motion, tamper, bypass and battery entities for recognized alarm devices.
Missing readings remain unknown; polling every 30 seconds can miss short events.
The hub battery is disabled by default; sensor and keypad batteries stay enabled.
Alarm peripherals remain separate devices, linked to their reported hub through
HA's via-device topology, without changing their entity IDs or individual areas.
Test with a separate account first; never rely on cloud polling as your security
system's sole monitor. No SOS or PIN-management commands are exposed.
Contacts and motion sensors provide Bypass sensor and Chime switches and an
Arming mode select. Bypass On excludes the sensor from alarm monitoring. All
configuration writes require a fresh confirmed disarmed parent hub and are
confirmed by cloud reads, without optimistic state changes or automatic resend.

The alarm's `triggered_by`, `myko_trigger_device_id` and `myko_trigger_rfid`
attributes identify a uniquely matched same-hub sensor from a type-8 event
while cloud alarm state is 5/6. Manual HA device names take priority. Sources
are unknown for unmatched/ambiguous events and clear on disarm; no separate
entity or inferred trigger from current sensor activity is added.

See the [alarm testing guide](https://github.com/Karmaus/myko_plus/blob/main/docs/alarm-testing.md) before enabling experimental alarm support.

- The development build synchronizes cloud device names without overwriting HA user names or changing entity IDs, device IDs or hub links.
- This integration uses the Myko+ cloud API and does not support local control.
- API behavior may change without notice from the provider.
- Feedback and contributions are welcome!

## Disclaimer

This project is not affiliated with or endorsed by Myko or Kingfisher.
