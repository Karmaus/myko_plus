"""Alarm settings writes must be guarded and confirmed by cloud reads."""

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_alarm_sensors import definitions
from test_plugs import Entity, load_definitions


class AlarmControlsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = definitions()
        self.ns.update({"SwitchEntity": Entity, "SelectEntity": Entity,
                        "asyncio": SimpleNamespace(Lock=asyncio.Lock, sleep=AsyncMock()),
                        "HomeAssistantError": RuntimeError, "MykoApiError": ValueError,
                        "EntityCategory": SimpleNamespace(CONFIG="config", DIAGNOSTIC="diagnostic"),
                        "ARMING_MODES": {"Away only": 0, "Home only": 1, "Home and Away": 2, "Never": 3}})
        load_definitions("alarm_controls.py", {"MykoAlarmControlEntity"}, self.ns)
        load_definitions("switch.py", {"MykoAlarmSettingSwitch", "async_setup_entry"}, self.ns)
        self.ns["setup_switches"] = self.ns["async_setup_entry"]
        self.ns["_looks_like_plug"] = lambda d: False
        self.ns["_looks_like_climate"] = lambda d: False
        load_definitions("select.py", {"MykoAlarmArmingModeSelect", "async_setup_entry"}, self.ns)
        self.sensor = {"_id": "contact", "model": "ALARM_CONTACT", "connected": True,
                       "parents": ",hub,", "rfid": "radio-contact",
                       "state": {"bypass": False, "chime": False, "armingMode": 2}}
        self.hub = {"_id": "hub", "model": "ALARM_HUB", "connected": True, "state": {"alarmState": 0}}
        self.coordinator = SimpleNamespace(
            data={"devices": [self.sensor, self.hub],
                  "states": {"contact": self.sensor["state"], "hub": self.hub["state"]}},
            last_update_success=True, async_refresh=AsyncMock(),
            api=SimpleNamespace(async_update_alarm_sensor_state=AsyncMock()),
        )
        self.switch = self.ns["MykoAlarmSettingSwitch"](self.coordinator, self.sensor, "bypass", "Bypass sensor")
        self.select = self.ns["MykoAlarmArmingModeSelect"](self.coordinator, self.sensor)

    def confirm_writes(self):
        async def patch(hub_id, rfid, params):
            self.assertEqual(hub_id, "hub")
            self.assertEqual(rfid, "radio-contact")
            self.sensor["state"].update(params)
        self.coordinator.api.async_update_alarm_sensor_state.side_effect = patch

    async def test_switch_both_directions_and_confirmation(self):
        self.confirm_writes()
        await self.switch.async_turn_on()
        self.assertTrue(self.switch.is_on)
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_with("hub", "radio-contact", {"bypass": True})
        await self.switch.async_turn_off()
        self.assertFalse(self.switch.is_on)
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_with("hub", "radio-contact", {"bypass": False})
        self.assertEqual(self.coordinator.async_refresh.await_count, 4)

    async def test_chime_writes_only_chime(self):
        self.confirm_writes()
        chime = self.ns["MykoAlarmSettingSwitch"](self.coordinator, self.sensor, "chime", "Chime")
        await chime.async_turn_on()
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_once_with("hub", "radio-contact", {"chime": True})
        self.assertFalse(self.switch.is_on)

    async def test_no_optimistic_success(self):
        with self.assertRaisesRegex(RuntimeError, "not confirmed"):
            await self.switch.async_turn_on()
        self.assertFalse(self.switch.is_on)
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_once()

    async def test_delayed_cloud_confirmation_does_not_resend(self):
        calls = 0
        async def refresh():
            nonlocal calls
            calls += 1
            if calls == 4:
                self.sensor["state"]["bypass"] = True
        self.coordinator.async_refresh.side_effect = refresh
        await self.switch.async_turn_on()
        self.assertTrue(self.switch.is_on)
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_once()

    async def test_failed_write_preserves_state(self):
        self.coordinator.api.async_update_alarm_sensor_state.side_effect = ValueError("bad")
        with self.assertRaisesRegex(RuntimeError, "could not be changed"):
            await self.switch.async_turn_on()
        self.assertFalse(self.switch.is_on)

    async def test_all_non_disarmed_or_unknown_hub_states_block_writes(self):
        for value in (1, 2, 3, 4, 5, 6, 7, 8, None, False, "0", 99):
            self.hub["state"]["alarmState"] = value
            with self.assertRaisesRegex(RuntimeError, "Disarm"):
                await self.switch.async_turn_on()
        self.coordinator.api.async_update_alarm_sensor_state.assert_not_awaited()

    async def test_fresh_read_rechecks_hub(self):
        async def refresh():
            self.hub["state"]["alarmState"] = 4
        self.coordinator.async_refresh.side_effect = refresh
        with self.assertRaises(RuntimeError):
            await self.switch.async_turn_on()
        self.coordinator.api.async_update_alarm_sensor_state.assert_not_awaited()

    async def test_failed_fetch_offline_or_ambiguous_hub_blocks(self):
        for change in ("failed", "offline", "hub_offline", "no_hub", "bad_parent", "no_radio"):
            with self.subTest(change=change):
                self.setUp()
                if change == "failed": self.coordinator.last_update_success = False
                if change == "offline": self.sensor["connected"] = False
                if change == "hub_offline": self.hub["connected"] = False
                if change == "no_hub": self.coordinator.data["devices"].remove(self.hub)
                if change == "bad_parent": self.sensor["parents"] = ",missing,"
                if change == "no_radio": self.sensor.pop("rfid")
                with self.assertRaises(RuntimeError):
                    await self.switch.async_turn_on()
                self.coordinator.api.async_update_alarm_sensor_state.assert_not_awaited()

    async def test_unknown_switch_not_treated_as_off(self):
        for value in (None, 0, "false"):
            self.sensor["state"]["bypass"] = value
            self.assertIsNone(self.switch.is_on)
            with self.assertRaises(RuntimeError):
                await self.switch.async_turn_on()
        self.coordinator.api.async_update_alarm_sensor_state.assert_not_awaited()

    async def test_unrelated_hub_is_not_used(self):
        self.coordinator.data["devices"].append(dict(self.hub, _id="other", state={"alarmState": 4}))
        self.confirm_writes()
        await self.switch.async_turn_on()
        self.coordinator.api.async_update_alarm_sensor_state.assert_awaited_once_with("hub", "radio-contact", {"bypass": True})

    async def test_arming_modes_and_invalid_options(self):
        self.confirm_writes()
        for option, value in self.ns["ARMING_MODES"].items():
            await self.select.async_select_option(option)
            self.assertEqual(self.select.current_option, option)
            self.assertEqual(self.sensor["state"]["armingMode"], value)
        with self.assertRaises(RuntimeError):
            await self.select.async_select_option("anything")
        for value in (None, True, "2", 99):
            self.sensor["state"]["armingMode"] = value
            self.assertIsNone(self.select.current_option)

    async def test_setup_only_peripheral_fields(self):
        hass = SimpleNamespace(data={"myko_plus": {"test": {"coordinator": self.coordinator}}})
        add = Mock()
        await self.ns["setup_switches"](hass, SimpleNamespace(entry_id="test"), add)
        self.assertEqual([e._state_key for e in add.call_args.args[0]], ["bypass", "chime"])
        await self.ns["async_setup_entry"](hass, SimpleNamespace(entry_id="test"), add)
        self.assertEqual(len(add.call_args.args[0]), 1)
        self.assertEqual(add.call_args.args[0][0]._state_key, "armingMode")
