"""Read-only alarm peripheral regressions using sanitized protocol examples."""

import math
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from test_plugs import CoordinatorEntity, Entity, load_definitions


def definitions():
    ns = {
        "DOMAIN": "myko_plus", "CoordinatorEntity": CoordinatorEntity,
        "BinarySensorEntity": Entity, "SensorEntity": Entity, "DeviceInfo": dict,
        "BinarySensorDeviceClass": SimpleNamespace(OPENING="opening", MOTION="motion", TAMPER="tamper"),
        "SensorDeviceClass": SimpleNamespace(BATTERY="battery"),
        "SensorStateClass": SimpleNamespace(MEASUREMENT="measurement"),
        "EntityCategory": SimpleNamespace(DIAGNOSTIC="diagnostic"),
        "PERCENTAGE": "%", "math": math,
    }
    load_definitions("entity_helpers.py", {
        "extract_device_id", "extract_device_name", "build_device_info",
        "device_for_device", "state_for_device",
    }, ns)
    load_definitions("alarm_sensor.py", {
        "alarm_device_type", "alarm_parent_id", "register_alarm_hubs", "MykoAlarmSensorEntity"
    }, ns)
    load_definitions("sensor.py", {"MykoAlarmBatterySensor", "_looks_like_plug_em", "async_setup_entry"}, ns)
    ns["setup_batteries"] = ns["async_setup_entry"]
    load_definitions("binary_sensor.py", {"MykoAlarmBinarySensor", "async_setup_entry"}, ns)
    return ns


class AlarmSensorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = definitions()
        self.device = {
            "_id": "contact-test", "name": "Front contact", "model": "ALARM_CONTACT",
            "connected": True,
            "state": {"contactState": True, "tamper": False, "bypass": True, "batteryLevel": 92},
        }
        self.coordinator = SimpleNamespace(
            data={"devices": [self.device], "states": {"contact-test": self.device["state"]}},
            last_update_success=True,
        )
        self.entity = self.ns["MykoAlarmBinarySensor"](
            self.coordinator, self.device, "contactState", "Contact", "opening"
        )

    def test_explicit_types_not_user_names(self):
        detect = self.ns["alarm_device_type"]
        for kind in ("ALARM_CONTACT", "ALARM_MOTION", "ALARM_KEYPAD", "ALARM_HUB"):
            for key in ("model", "profile_name"):
                self.assertEqual(detect({key: kind}), kind)
            self.assertEqual(detect({"state": {"deviceName": kind}}), kind)
        for device in ({"name": "ALARM_CONTACT"}, {"model": "LIGHT_RGB"},
                       {"state": []}, {"model": {}}, {}):
            self.assertIsNone(detect(device))

    def test_boolean_readings_and_unknown_values(self):
        self.assertTrue(self.entity.is_on)
        self.device["state"]["contactState"] = False
        self.assertFalse(self.entity.is_on)
        for value in (None, "false", "true", 0, 1, [], {}):
            self.device["state"]["contactState"] = value
            self.assertIsNone(self.entity.is_on)
        self.device["state"].pop("contactState")
        self.assertIsNone(self.entity.is_on)

    def test_uses_latest_coordinator_data(self):
        self.coordinator.data["states"] = {"contact-test": {"contactState": False}}
        self.assertFalse(self.entity.is_on)
        self.coordinator.data["states"] = {}
        self.assertIsNone(self.entity.is_on)

    def test_availability_respects_failures_offline_and_removed_devices(self):
        self.assertTrue(self.entity.available)
        self.coordinator.last_update_success = False
        self.assertFalse(self.entity.available)
        self.coordinator.last_update_success = True
        self.device["connected"] = False
        self.assertFalse(self.entity.available)
        self.coordinator.data = {"devices": [], "states": {}}
        self.assertFalse(self.entity.available)
        self.coordinator.data = None
        self.assertFalse(self.entity.available)

    def test_identity_and_no_raw_state_attributes(self):
        self.assertEqual(self.entity._attr_unique_id, "contact-test_contactState")
        self.assertEqual(self.entity._attr_device_info["identifiers"], {("myko_plus", "contact-test")})
        self.assertFalse(hasattr(self.entity, "extra_state_attributes"))
        self.assertFalse(hasattr(self.entity, "async_turn_on"))

    def test_hub_link_preserves_peripheral_identity(self):
        class ModernDeviceInfo(dict):
            __annotations__ = {"via_device_id": str}
        self.ns["DeviceInfo"] = ModernDeviceInfo
        hub = {"_id": "hub-test", "model": "ALARM_HUB", "state": {}}
        self.coordinator.data["devices"].append(hub)
        self.coordinator.alarm_hub_registry_ids = {"hub-test": "ha-hub-id"}
        for kind in ("ALARM_CONTACT", "ALARM_MOTION", "ALARM_KEYPAD"):
            self.device.update(model=kind, parents=",hub-test,")
            entity = self.ns["MykoAlarmBatterySensor"](self.coordinator, self.device)
            self.assertEqual(entity._attr_device_info["via_device_id"], "ha-hub-id")
            self.assertEqual(entity._attr_device_info["identifiers"], {("myko_plus", "contact-test")})
            self.assertEqual(entity._attr_unique_id, "contact-test_batteryLevel")
        self.ns["DeviceInfo"] = dict
        entity = self.ns["MykoAlarmBatterySensor"](self.coordinator, self.device)
        self.assertEqual(entity._attr_device_info["via_device"], ("myko_plus", "hub-test"))

    def test_no_inferred_or_cross_account_parent(self):
        self.coordinator.data["devices"].append({"_id": "hub", "model": "ALARM_HUB"})
        self.coordinator.alarm_hub_registry_ids = {"hub": "ha-hub-id"}
        for parents in (None, [], "", ",missing,", ",contact-test,", ",hub,nested,"):
            self.device["parents"] = parents
            self.assertIsNone(self.ns["alarm_parent_id"](self.device, self.coordinator.data["devices"]))
            entity = self.ns["MykoAlarmBatterySensor"](self.coordinator, self.device)
            self.assertNotIn("via_device", entity._attr_device_info)
            self.assertNotIn("via_device_id", entity._attr_device_info)
        self.device.update(model="ALARM_HUB", parents=",hub,")
        self.assertIsNone(self.ns["alarm_parent_id"](self.device, self.coordinator.data["devices"]))

    def test_explicit_parent_with_multiple_hubs(self):
        devices = [{"_id": "hub-a", "model": "ALARM_HUB"}, {"_id": "hub-b", "model": "ALARM_HUB"}]
        self.device["parents"] = ",hub-b,"
        self.assertEqual(self.ns["alarm_parent_id"](self.device, devices), "hub-b")

    def test_register_hubs_before_entities_without_commands(self):
        registry = SimpleNamespace(async_get_or_create_from_info=Mock(return_value=SimpleNamespace(id="ha-hub-id")))
        self.ns["dr"] = SimpleNamespace(async_get=lambda hass: registry)
        self.coordinator.data["devices"].extend([None, {}, {"model": "ALARM_HUB"},
                                                {"_id": "hub", "model": "ALARM_HUB", "state": {}}])
        self.ns["register_alarm_hubs"](object(), self.coordinator, "entry-test")
        self.assertEqual(self.coordinator.alarm_hub_registry_ids, {"hub": "ha-hub-id"})
        registry.async_get_or_create_from_info.assert_called_once()
        self.assertEqual(registry.async_get_or_create_from_info.call_args.kwargs["config_entry_id"], "entry-test")

    def test_battery_range_and_invalid_values(self):
        battery = self.ns["MykoAlarmBatterySensor"](self.coordinator, self.device)
        for value in (0, 100, 92, 82.5):
            self.device["state"]["batteryLevel"] = value
            self.assertEqual(battery.native_value, value)
        for value in (True, False, None, "92", -1, 101, float("nan"), float("inf")):
            self.device["state"]["batteryLevel"] = value
            self.assertIsNone(battery.native_value)
        self.assertEqual(battery._attr_unique_id, "contact-test_batteryLevel")

    def test_only_hub_battery_disabled_by_default(self):
        for kind in ("ALARM_HUB", "ALARM_CONTACT", "ALARM_MOTION", "ALARM_KEYPAD"):
            for identity in ({"model": kind}, {"profile_name": kind},
                             {"state": {"deviceName": kind}}):
                device = {"_id": "device-test", **identity}
                battery = self.ns["MykoAlarmBatterySensor"](self.coordinator, device)
                self.assertEqual(battery._attr_entity_registry_enabled_default, kind != "ALARM_HUB")

    async def test_setup_only_recognized_present_fields(self):
        self.coordinator.data["devices"].extend([
            None, {}, {"model": "ALARM_CONTACT"},
            {"_id": "light", "model": "LIGHT_RGB", "state": {"contactState": True}},
            {"_id": "keypad", "model": "ALARM_KEYPAD"},
            {"_id": "motion", "model": "ALARM_MOTION"},
        ])
        self.coordinator.data["states"].update({
            "light": {"contactState": True, "batteryLevel": 50},
            "keypad": {"batteryLevel": 94}, "motion": {"motionState": False},
        })
        hass = SimpleNamespace(data={"myko_plus": {"test": {"coordinator": self.coordinator}}})
        add = Mock()
        await self.ns["async_setup_entry"](hass, SimpleNamespace(entry_id="test"), add)
        entities = add.call_args.args[0]
        self.assertEqual(len(entities), 4)
        self.assertEqual({e._attr_unique_id for e in entities}, {
            "contact-test_contactState", "contact-test_tamper", "contact-test_bypass", "motion_motionState"
        })
        self.assertEqual(entities[0]._attr_device_class, "opening")
        self.assertEqual(entities[1]._attr_device_class, "tamper")
        self.assertEqual(entities[1]._attr_entity_category, "diagnostic")
        self.assertEqual(entities[3]._attr_device_class, "motion")
        await self.ns["setup_batteries"](hass, SimpleNamespace(entry_id="test"), add)
        self.assertEqual({e._attr_unique_id for e in add.call_args.args[0]}, {
            "contact-test_batteryLevel", "keypad_batteryLevel"
        })
