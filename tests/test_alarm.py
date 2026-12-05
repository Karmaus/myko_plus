"""Protocol and safety regression tests; not a physical alarm certification."""

from enum import IntFlag, StrEnum
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from test_plugs import CoordinatorEntity, Entity, load_definitions


class AlarmState(StrEnum):
    DISARMED = "disarmed"
    ARMING = "arming"
    ARMED_AWAY = "armed_away"
    ARMED_HOME = "armed_home"
    TRIGGERED = "triggered"


class Features(IntFlag):
    ARM_HOME = 1
    ARM_AWAY = 2


class ResponseError(Exception):
    status = 401


def definitions():
    ns = {
        "DOMAIN": "myko_plus", "DEFAULT_BASE_URL": "https://example.invalid",
        "CoordinatorEntity": CoordinatorEntity, "AlarmControlPanelEntity": Entity,
        "AlarmControlPanelEntityFeature": Features, "AlarmControlPanelState": AlarmState,
        "CodeFormat": SimpleNamespace(NUMBER="number"), "DeviceInfo": dict,
        "HomeAssistantError": RuntimeError, "ClientResponseError": ResponseError,
        "_LOGGER": Mock(),
    }
    load_definitions("entity_helpers.py", {
        "extract_device_id", "extract_device_name", "build_device_info",
        "device_for_device", "state_for_device",
    }, ns)
    load_definitions("api.py", {
        "MykoApiError", "MykoAuthError", "MykoInvalidPinError", "MykoApiClient",
    }, ns)
    load_definitions("alarm_sensor.py", {"alarm_device_type", "alarm_parent_id"}, ns)
    load_definitions("alarm_control_panel.py", {
        "is_alarm_hub", "alarm_state_from_value", "alarm_trigger_source", "MykoAlarmControlPanel", "async_setup_entry",
    }, ns)
    return ns


class AlarmTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = definitions()
        self.device = {"_id": "alarm-test", "name": "Living Room Alarm", "model": "ALARM_HUB",
                       "reference": "virtual", "connected": True, "state": {"alarmState": 3}}
        self.coordinator = SimpleNamespace(
            data={"devices": [self.device], "states": {"alarm-test": self.device["state"]}},
            last_update_success=True, async_request_refresh=AsyncMock(),
            api=SimpleNamespace(async_update_device_state=AsyncMock(),
                                async_update_secured_device_state=AsyncMock()),
        )
        self.entity = self.ns["MykoAlarmControlPanel"](self.coordinator, self.device)

    def test_explicit_identification(self):
        for field in ("model", "profile_name"):
            self.assertTrue(self.ns["is_alarm_hub"]({field: "ALARM_HUB"}))
        self.assertTrue(self.ns["is_alarm_hub"]({"state": {"deviceName": "ALARM_HUB"}}))
        for device in ({"name": "ALARM_HUB"}, {"model": "ALARM_CONTACT"},
                       {"model": "ALARM_KEYPAD"}, {"state": []}, {}):
            self.assertFalse(self.ns["is_alarm_hub"](device))

    def test_state_mapping(self):
        expected = [AlarmState.DISARMED, AlarmState.ARMING, AlarmState.ARMING,
                    AlarmState.ARMED_AWAY, AlarmState.ARMED_HOME,
                    AlarmState.TRIGGERED, AlarmState.TRIGGERED, AlarmState.TRIGGERED]
        for value, state in enumerate(expected):
            self.assertEqual(self.ns["alarm_state_from_value"](value), state)
        for value in (8, 9, -1, None, True, False, "0", 0.1, [], {}):
            self.assertIsNone(self.ns["alarm_state_from_value"](value))

    async def test_arm_commands_do_not_optimistically_change_state(self):
        await self.entity.async_alarm_arm_home()
        self.coordinator.api.async_update_device_state.assert_awaited_with("alarm-test", {"alarmState": 2})
        await self.entity.async_alarm_arm_away()
        self.coordinator.api.async_update_device_state.assert_awaited_with("alarm-test", {"alarmState": 1})
        self.assertEqual(self.entity.alarm_state, AlarmState.ARMED_AWAY)
        self.assertEqual(self.coordinator.async_request_refresh.await_count, 2)

    async def test_disarm_preserves_pin_and_requires_cloud_confirmation(self):
        await self.entity.async_alarm_disarm("001234")
        self.coordinator.api.async_update_secured_device_state.assert_awaited_once_with(
            "alarm-test", "001234", {"alarmState": 0})
        self.assertEqual(self.entity.alarm_state, AlarmState.ARMED_AWAY)
        self.assertNotIn("001234", repr(self.entity.extra_state_attributes))

    async def test_invalid_pin_is_not_sent(self):
        for code in (None, "", "123", "123456789", "abcd", "１２３４", 1234):
            with self.subTest(code=code), self.assertRaises(RuntimeError):
                await self.entity.async_alarm_disarm(code)
        self.coordinator.api.async_update_secured_device_state.assert_not_awaited()

    async def test_rejected_pin_leaves_state_unchanged(self):
        self.coordinator.api.async_update_secured_device_state.side_effect = self.ns["MykoInvalidPinError"]("bad")
        with self.assertRaisesRegex(RuntimeError, "PIN was rejected"):
            await self.entity.async_alarm_disarm("001234")
        self.assertEqual(self.entity.alarm_state, AlarmState.ARMED_AWAY)
        self.coordinator.async_request_refresh.assert_not_awaited()

    async def test_offline_or_failed_update_prevents_commands(self):
        self.device["connected"] = False
        self.assertFalse(self.entity.available)
        with self.assertRaises(RuntimeError):
            await self.entity.async_alarm_arm_home()
        self.device["connected"] = True
        self.coordinator.last_update_success = False
        self.assertFalse(self.entity.available)
        self.coordinator.api.async_update_device_state.assert_not_awaited()

    def test_bypass_is_unknown_and_testing_requires_opt_in(self):
        self.device["state"]["alarmState"] = 8
        self.assertIsNone(self.entity.alarm_state)
        self.assertTrue(self.entity.extra_state_attributes["bypass_required"])
        self.assertFalse(self.entity._attr_entity_registry_enabled_default)

    def test_alarm_is_not_misclassified_as_light(self):
        load_definitions("light.py", {"_collect_device_strings", "_looks_like_light"}, self.ns)
        self.assertFalse(self.ns["_looks_like_light"](self.device))
        self.assertTrue(self.ns["_looks_like_light"]({"model": "LIGHT_RGB"}))

    def trigger_fixture(self):
        source = {"_id": "contact", "name": "Door", "model": "ALARM_CONTACT",
                  "parents": ",alarm-test,", "rfid": "0012345678", "state": {"contactState": False}}
        self.coordinator.data["devices"].append(source)
        self.device["state"].update(alarmState=5, event={"author": source["rfid"], "type": 8, "time": 1700000000})
        return source

    def test_trigger_source_uses_radio_id_not_current_activity(self):
        self.trigger_fixture()
        for value in (5, 6):
            self.device["state"]["alarmState"] = value
            attrs = self.entity.extra_state_attributes
            self.assertEqual(attrs["triggered_by"], "Door")
            self.assertEqual(attrs["myko_trigger_device_id"], "contact")
            self.assertEqual(attrs["myko_trigger_rfid"], "0012345678")
            self.assertNotIn("event", attrs)
            self.assertNotIn("time", attrs)

    def test_trigger_source_clears_outside_sensor_trigger_states(self):
        self.trigger_fixture()
        for value in (0, 1, 2, 3, 4, 7, 8, None, "5", True):
            self.device["state"]["alarmState"] = value
            self.assertIsNone(self.entity.extra_state_attributes["triggered_by"])

    def test_trigger_source_rejects_unknown_or_user_events(self):
        self.trigger_fixture()
        for event in (None, [], {}, {"author": "Karma", "type": 0},
                      {"author": "0012345678", "type": "8"},
                      {"author": "0012345678", "type": 9},
                      {"author": 12345678, "type": 8},
                      {"author": "12345678", "type": 8},
                      {"author": " 0012345678", "type": 8}):
            self.device["state"]["event"] = event
            self.assertIsNone(self.entity.extra_state_attributes["triggered_by"])

    def test_trigger_source_rejects_ambiguous_radio_addresses(self):
        source = self.trigger_fixture()
        self.coordinator.data["devices"].append(dict(source, _id="duplicate"))
        self.assertIsNone(self.entity.extra_state_attributes["triggered_by"])

    def test_trigger_source_requires_explicit_same_hub_sensor(self):
        source = self.trigger_fixture()
        for fields in ({"parents": ",another-hub,"}, {"parents": None},
                       {"parents": ",alarm-test,another-hub,"},
                       {"model": "ALARM_KEYPAD"}, {"model": "LIGHT_RGB"}):
            candidate = {**source, **fields}
            self.coordinator.data["devices"] = [self.device, candidate]
            self.assertIsNone(self.entity.extra_state_attributes["triggered_by"])

    def test_trigger_source_follows_cloud_rename(self):
        source = self.trigger_fixture()
        source["name"] = "Windows"
        source["model"] = "ALARM_MOTION"
        self.assertEqual(self.entity.extra_state_attributes["triggered_by"], "Windows")

    def test_trigger_source_prefers_manual_ha_name(self):
        self.trigger_fixture()
        registry = SimpleNamespace(async_get_device=Mock(return_value=SimpleNamespace(name_by_user="My front door")))
        self.ns["dr"] = SimpleNamespace(async_get=lambda hass: registry)
        self.entity.hass = object()
        self.assertEqual(self.entity.extra_state_attributes["triggered_by"], "My front door")
        registry.async_get_device.assert_called_once_with(identifiers={("myko_plus", "contact")})

    def test_trigger_name_lookup_is_scoped_to_entry_on_modern_ha(self):
        self.trigger_fixture()
        registry = SimpleNamespace(async_get_device_by_identifier=Mock(return_value=SimpleNamespace(name_by_user="My door")))
        self.ns["dr"] = SimpleNamespace(async_get=lambda hass: registry)
        self.entity._config_entry_id = "test-entry"
        self.entity.hass = object()
        self.assertEqual(self.entity.extra_state_attributes["triggered_by"], "My door")
        registry.async_get_device_by_identifier.assert_called_once_with(("myko_plus", "contact"), config_entry_id="test-entry")

    async def test_setup_only_adds_identified_hubs(self):
        self.coordinator.data["devices"].extend([None, {}, {"model": "ALARM_HUB"},
                                                {"_id": "contact", "model": "ALARM_CONTACT"}])
        hass = SimpleNamespace(data={"myko_plus": {"test": {"coordinator": self.coordinator}}})
        add = Mock()
        await self.ns["async_setup_entry"](hass, SimpleNamespace(entry_id="test"), add)
        self.assertEqual(len(add.call_args.args[0]), 1)


class AlarmApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = definitions()
        self.api = self.ns["MykoApiClient"](None)

    async def test_secured_request_shape(self):
        self.api._request = AsyncMock(return_value={})
        await self.api.async_update_secured_device_state("test", "001234", {"alarmState": 0})
        self.api._request.assert_awaited_once_with(
            "patch", "/v1/devices/test/secured/state",
            json={"pincode": "001234", "parameters": {"alarmState": 0}})
        self.ns["_LOGGER"].debug.assert_not_called()

    async def test_alarm_subdevice_request_shape_and_validation(self):
        self.api._request = AsyncMock(return_value={})
        await self.api.async_update_alarm_sensor_state("hub", "radio", {"bypass": True})
        self.api._request.assert_awaited_once_with(
            "patch", "/v1/devices/hub/sub-devices/state", json={"parameters": {"radio": {"bypass": True}}})
        for params in ({}, {"power": True}, {"bypass": 1}, {"chime": "true"}, {"armingMode": True}, {"armingMode": 4}):
            with self.assertRaises(self.ns["MykoApiError"]):
                await self.api.async_update_alarm_sensor_state("hub", "radio", params)

    async def test_api_also_rejects_malformed_pin(self):
        self.api._request = AsyncMock()
        with self.assertRaises(self.ns["MykoInvalidPinError"]):
            await self.api.async_update_secured_device_state("test", "bad", {"alarmState": 0})
        self.api._request.assert_not_awaited()

    async def test_pin_error_does_not_refresh_account_token(self):
        for key in ("errId", "code"):
            with self.subTest(key=key):
                response = SimpleNamespace(
                    raise_for_status=Mock(side_effect=ResponseError()),
                    text=AsyncMock(return_value='{"error":{}}'),
                    json=AsyncMock(return_value={"error": {key: "HEP_401_0000"}}),
                )
                context = type("ResponseContext", (), {
                    "__aenter__": AsyncMock(return_value=response),
                    "__aexit__": AsyncMock(return_value=False),
                })()
                self.api._session = SimpleNamespace(request=Mock(return_value=context))
                self.api.async_reauthenticate = AsyncMock()
                with self.assertRaises(self.ns["MykoInvalidPinError"]):
                    await self.api._request("patch", "/v1/devices/test/secured/state")
                self.api.async_reauthenticate.assert_not_awaited()
                self.api._session.request.assert_called_once()

    async def test_server_error_body_is_not_exposed(self):
        self.api._request = AsyncMock(side_effect=self.ns["MykoApiError"]("echo PIN 001234"))
        with self.assertRaises(self.ns["MykoApiError"]) as caught:
            await self.api.async_update_secured_device_state("test", "001234", {"alarmState": 0})
        self.assertNotIn("001234", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
