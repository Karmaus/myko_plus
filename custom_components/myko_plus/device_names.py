"""Keep cloud-provided device names separate from HA user overrides."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .entity_helpers import extract_device_id, extract_device_name


def async_setup_device_name_sync(hass, entry, coordinator) -> None:
    """Update existing devices only; never rename entity IDs or user names."""
    registry = dr.async_get(hass)

    @callback
    def sync_names() -> None:
        if not coordinator.last_update_success:
            return
        for device in (coordinator.data or {}).get("devices", []):
            if not isinstance(device, dict):
                continue
            cloud_id = extract_device_id(device)
            # Missing cloud names must not replace a useful name with a fallback.
            name = extract_device_name(device)
            if not cloud_id or name == "Myko device":
                continue
            if hasattr(registry, "async_get_device_by_identifier"):
                registered = registry.async_get_device_by_identifier(
                    (DOMAIN, cloud_id), config_entry_id=entry.entry_id
                )
            else:
                registered = registry.async_get_device(identifiers={(DOMAIN, cloud_id)})
            if registered is None:
                continue
            owner = getattr(registered, "config_entry_id", None)
            if owner is not None:
                if owner != entry.entry_id:
                    continue
            elif entry.entry_id not in getattr(registered, "config_entries", ()):
                continue
            if registered.name != name:
                registry.async_update_device(registered.id, name=name)

    entry.async_on_unload(coordinator.async_add_listener(sync_names))
    sync_names()
