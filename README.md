# Myko+ Home Assistant Integration

A custom Home Assistant integration for controlling Myko+ smart devices through the Myko cloud API.

This integration currently allows you to:
- Control Myko+ lights (bulbs)
- Control supported Myko+ portable AC units
- Turn Myko+ smart plugs (`PLUG` and `PLUG_EM`) on and off
- Adjust brightness, color temperature, RGB color, and effects
- Set HVAC mode, target temperature, fan speed, swing, and sleep mode for supported ACs
- Keep device states in sync with the cloud
- Test experimental alarm hub and peripheral support on `main` (not in the v0.1.4 release)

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

### Experimental Alarm Hubs (Local Development)

`ALARM_HUB` support is available experimentally on `main` and is not included in the published
v0.1.4 release. It is inferred from Myko+ 3.2.1; Home/Away commands, PIN disarming,
app synchronization and HA reload/restart have been tested on a simulated alarm.
Physical alarm behavior has not been validated.

The alarm entity supports Home/Away arming and PIN-protected disarming. It is
disabled by default: enable it only for a separate test account initially. PINs
are not stored by the integration. No SOS or PIN-management commands are exposed.
States are cloud-polled, not realtime, and never updated
optimistically after a command. Do not rely on this experimental integration as
your security system's sole monitor or control.

See the [experimental alarm testing guide](docs/alarm-testing.md) for installation,
known limitations and the feedback checklist. Community hardware testing is welcome.

The experimental build also exposes read-only `ALARM_CONTACT` opening status,
`ALARM_MOTION` motion status, tamper and bypass indicators when present, and
battery percentages for recognized alarm devices, including keypads and hubs.
Only the hub battery is disabled by default until its semantics are verified;
sensor and keypad batteries remain enabled. Users can opt in to the hub battery.
Contacts, motion sensors and keypads remain separate devices but are linked to
their explicitly reported alarm hub through HA's via-device topology. Their
device/entity IDs, individual areas and settings are preserved. No association
is guessed when parent metadata is missing or belongs to a different account.
The Bypassed diagnostic indicator is read-only. Separate configuration controls
provide Bypass sensor, Chime and Arming mode (Away only, Home only, Home and Away,
Never) for contacts and motion sensors. Bypass On excludes the sensor from alarm
monitoring. These settings require a fresh confirmed disarmed parent hub; they
do not arm/disarm the alarm or manage temporary hub-wide bypass. Writes target
the sensor's radio identifier through its parent hub, and cloud confirmation
can take several seconds. Existing settings are never changed during setup.
Missing/malformed readings remain
unknown; offline devices or failed cloud updates are unavailable. These entities
use the same 30-second polling, which can miss short motion events.

While a sensor-triggered alarm is active, `triggered_by` shows the sensor name
when a type-8 event author exactly matches one contact/motion radio identifier
under that hub. HA device-name overrides take precedence. Diagnostic attributes
`myko_trigger_device_id` and `myko_trigger_rfid` identify the matched sensor.
Unknown, ambiguous, user-authored or SOS events do not guess a source; these
attributes clear outside cloud alarm states 5/6. The cloud event timestamp is
not exposed because the simulator returned a one-hour offset.

### General

- The development build synchronizes cloud device names on each successful update. HA device/entity names set manually remain authoritative; entity IDs and device links are not renamed.
- This integration uses the Myko+ cloud API and does not support local control.
- Device state is currently read from the `/devices` payload, with per-device fallback only when inline state is missing.
- API behavior may change without notice from the provider.
- Feedback and contributions are welcome!

## Disclaimer

This project is not affiliated with or endorsed by Myko or Kingfisher.
