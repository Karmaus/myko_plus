"""Cloud device rename regressions without a running HA installation."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from test_plugs import load_definitions


class DeviceNameTests(unittest.TestCase):
    def setUp(self):
        self.device = {"_id": "motion", "name": "Entrance"}
        self.registered = SimpleNamespace(
            id="ha-motion", name="Old motion", name_by_user=None,
            config_entry_id="test-entry",
        )
        self.registry = SimpleNamespace(
            async_get_device=Mock(return_value=self.registered),
            async_update_device=Mock(),
        )
        self.remove = Mock()
        self.coordinator = SimpleNamespace(
            data={"devices": [self.device]}, last_update_success=True,
            async_add_listener=Mock(return_value=self.remove),
        )
        self.entry = SimpleNamespace(entry_id="test-entry", async_on_unload=Mock())
        self.ns = {"DOMAIN": "myko_plus", "callback": lambda f: f,
                   "dr": SimpleNamespace(async_get=lambda hass: self.registry)}
        load_definitions("entity_helpers.py", {"extract_device_id", "extract_device_name"}, self.ns)
        load_definitions("device_names.py", {"async_setup_device_name_sync"}, self.ns)

    def setup_sync(self):
        self.ns["async_setup_device_name_sync"](object(), self.entry, self.coordinator)
        return self.coordinator.async_add_listener.call_args.args[0]

    def test_initial_sync_changes_only_integration_name(self):
        self.setup_sync()
        self.registry.async_update_device.assert_called_once_with("ha-motion", name="Entrance")
        self.entry.async_on_unload.assert_called_once_with(self.remove)

    def test_user_device_override_is_never_written(self):
        self.registered.name_by_user = "My custom hallway"
        self.setup_sync()
        self.registry.async_update_device.assert_called_once_with("ha-motion", name="Entrance")
        self.assertEqual(self.registered.name_by_user, "My custom hallway")

    def test_periodic_rename_and_unchanged_name(self):
        self.registered.name = "Entrance"
        listener = self.setup_sync()
        self.registry.async_update_device.assert_not_called()
        self.device["name"] = "New Entrance"
        listener()
        self.registry.async_update_device.assert_called_once_with("ha-motion", name="New Entrance")

    def test_wrong_entry_and_unknown_device_are_ignored(self):
        self.registered.config_entry_id = "other-entry"
        listener = self.setup_sync()
        self.registry.async_get_device.return_value = None
        listener()
        self.registry.async_update_device.assert_not_called()

    def test_legacy_config_entries_membership(self):
        del self.registered.config_entry_id
        self.registered.config_entries = {"test-entry"}
        self.setup_sync()
        self.registry.async_update_device.assert_called_once_with("ha-motion", name="Entrance")

    def test_modern_lookup_is_entry_scoped(self):
        self.registry.async_get_device_by_identifier = Mock(return_value=self.registered)
        self.setup_sync()
        self.registry.async_get_device_by_identifier.assert_called_once_with(
            ("myko_plus", "motion"), config_entry_id="test-entry")
        self.registry.async_get_device.assert_not_called()

    def test_missing_names_ids_and_failed_updates_are_ignored(self):
        self.coordinator.data["devices"] = [None, {}, {"_id": "motion", "name": "  "}, {"name": "Door"}]
        listener = self.setup_sync()
        self.coordinator.data["devices"] = [self.device]
        self.coordinator.last_update_success = False
        listener()
        self.registry.async_update_device.assert_not_called()


if __name__ == "__main__":
    unittest.main()
