# Experimental Alarm Testing

Maintainer: Karmaus

Alarm support is included starting with v0.1.5 and is **experimental**. It has
been exercised against a simulated Myko+ alarm, not certified on physical
security hardware. The alarm control panel entity is disabled by default;
existing light, portable AC and plug support remains available.

Do not rely on this integration as your security system's sole monitor or
control. Keep the official app available. If your alarm is professionally
monitored, coordinate with the monitoring provider before any triggering test.
Use a separate test account/system where possible.

## Installing and Enabling Alarm Support

1. Back up your existing integration and Home Assistant configuration.
2. Update Myko+ to v0.1.5 or later through HACS. For manual installation, obtain the matching GitHub release and replace only `custom_components/myko_plus` in your HA configuration. Do not copy test scripts or private account data.
3. Check that the installed manifest version matches the release you selected.
4. Restart Home Assistant and check the Myko+ integration for setup errors.
5. The alarm control panel entity is disabled by default. Enable it explicitly on the test alarm's device page when ready to test. No arming command is sent by setup.

If testing a development commit instead of a release, use the matching files
from `main` and include the commit hash in feedback. Back up local
device-specific fixes before replacing files. Restore your backup and restart
HA if you need to return to the previous build.

## Included Functionality

- Home/Away arming and PIN-protected disarming for explicitly identified `ALARM_HUB` devices.
- Contact/opening, motion, tamper and bypass status for `ALARM_CONTACT` and `ALARM_MOTION` devices.
- Battery readings for recognized hubs, contacts, motion sensors and keypads. Hub battery is disabled by default because its meaning is not verified; peripheral batteries stay enabled.
- Bypass and Chime configuration switches, plus Away only, Home only, Home and Away, and Never arming participation modes.
- Separate peripheral devices linked to their reported hub through HA's via-device topology.
- Cloud device-name updates without overwriting names manually assigned in HA or changing entity IDs.
- Trigger-source attributes on the alarm entity when a qualifying event identifies exactly one sensor of that hub.

Sensor configuration writes require a fresh confirmed disarmed hub and are
confirmed by cloud reads. Bypass On excludes that sensor from alarm monitoring.
These controls do not implement temporary hub-wide bypass. No SOS control or
PIN-management function is exposed. Disarming accepts an existing PIN; the
integration does not store it as configuration or intentionally log it.

## Trigger Source Attributes

The existing alarm entity exposes:

| Attribute | Meaning |
| --- | --- |
| `triggered_by` | Matched sensor name; a manual HA device-name override takes priority. |
| `myko_trigger_device_id` | The matched Myko device identifier. |
| `myko_trigger_rfid` | The matched sensor radio identifier. |

Resolution currently requires cloud alarm state 5 or 6 and an integer type-8
event whose `author` exactly matches one numeric radio identifier belonging to
a contact or motion sensor explicitly linked to this hub. A contact-triggered
source was verified on the simulator. Motion-only source reporting still needs
live validation. Unknown event types, user-authored events, SOS and ambiguous
matches do not guess a source. Current sensor activity is not used as proof.
The attributes clear when the qualifying trigger state ends, including disarm;
they are not a persistent last-trigger history. They can be used in dashboards
and notification automations as entity attributes.

## Validation and Known Limitations

The simulator tests covered Home/Away commands, correct-PIN disarming,
wrong-PIN rejection without treating it as token expiry, app-to-HA sensor and
setting synchronization, cloud renames, hub/peripheral links, reload/restart
without duplicates, automatic contact triggering and trigger-source clearing.
The local regression suite contains 59 passing tests at publication.

Important remaining limitations:

- Polling is every 30 seconds, not realtime. Short events can be missed and command confirmation may lag the app. A successful cloud PATCH is not treated as proof of the final alarm state.
- Cloud state 5 currently maps conservatively to HA Triggered. It may represent an entry-delay stage before state 6 (Alarming); the full transition still needs comparison with the official app on hardware.
- The simulator's raw event timestamp was approximately one hour ahead of the observed timeline. It is deliberately not exposed as an authoritative trigger timestamp.
- Unknown or malformed sensor readings remain unknown; offline devices or failed refreshes become unavailable rather than being presented as safe/closed.
- Physical siren behavior, motion-only trigger attribution, prolonged network outages, long-running token recovery and hardware-specific differences still need community validation.
- No settings, PINs, bypass choices or arming modes are automatically changed on setup. Existing manually enabled hub-battery entities are not forcibly disabled.

## Suggested Test Order

1. Check discovery, device models, hub links, battery values and offline handling before enabling any alarm control.
2. Compare contact, motion and tamper readings against the official app.
3. With the hub disarmed, compare Bypass, Chime and Home/Away participation changes in both directions. Restore the original settings afterward.
4. Verify Home/Away arming and disarming with an existing valid PIN. Wrong-PIN tests should leave the alarm armed and should not produce token-refresh loops.
5. Only on a safe test system, observe automatic contact and motion triggering. Compare the app, HA state, and trigger-source attributes. Disarm immediately after the test.
6. Compare the app during the state 5 to 6 transition and note any entry delay.
7. Test a device rename, HA manual-name override, integration reload and HA restart. Confirm entity IDs remain stable and no duplicates appear.
8. Observe recovery after temporary connectivity loss and normal operation over 24-48 hours. Do not leave an unattended automatic arming test running.

## Reporting Results

Please open a GitHub issue with a concise title such as
`[Alarm testing] <model> - <feature/result>` and include:

- Home Assistant version and Myko+ release version, or the exact Git commit for a development build.
- Myko+ app version, hub/peripheral models, firmware versions and account region if relevant.
- Whether the system is simulated or physical, and the exact steps to reproduce.
- Expected result, observed result in the official app, and observed result in HA.
- Whether Home/Away, PIN disarm, sensor settings, trigger-source reporting and reload/restart worked.
- Sanitized error messages and the approximate polling delay, without complete cloud payloads.

Never post PINs, passwords, access/refresh tokens, authorization headers,
account/home identifiers or raw alarm configuration. Redact device/radio IDs
and personal names in screenshots or logs; stable placeholders are sufficient
to explain whether an event author matched a sensor. Do not upload `.storage`
files, packet captures or emulator account exports to a public issue.
