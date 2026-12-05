"""Shared identity and hub topology for explicitly identified alarm devices."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity_helpers import (
    build_device_info,
    device_for_device,
    extract_device_id,
    extract_device_name,
    state_for_device,
)


def alarm_device_type(device: dict[str, Any]) -> str | None:
    state = device.get("state")
    candidates = [device.get("model"), device.get("profile_name")]
    if isinstance(state, dict):
        candidates.append(state.get("deviceName"))
    for candidate in candidates:
        if candidate in ("ALARM_HUB", "ALARM_CONTACT", "ALARM_MOTION", "ALARM_KEYPAD"):
            return candidate
    return None


def alarm_parent_id(device: dict[str, Any], devices: list[Any]) -> str | None:
    """Only link explicit direct-parent metadata to a hub in this account."""
    if alarm_device_type(device) not in ("ALARM_CONTACT", "ALARM_MOTION", "ALARM_KEYPAD"):
        return None
    parents = device.get("parents")
    ids = [part for part in parents.split(",") if part] if isinstance(parents, str) else []
    if len(ids) != 1 or ids[0] == extract_device_id(device):
        return None
    parent = device_for_device(devices, ids[0])
    return ids[0] if alarm_device_type(parent) == "ALARM_HUB" else None


def register_alarm_hubs(hass, coordinator, entry_id: str) -> None:
    """Ensure hubs exist even when their alarm/battery entities are disabled."""
    registry = dr.async_get(hass)
    hub_ids = {}
    for device in (coordinator.data or {}).get("devices", []):
        if not isinstance(device, dict) or alarm_device_type(device) != "ALARM_HUB":
            continue
        device_id = extract_device_id(device)
        if not device_id:
            continue
        info = build_device_info(DOMAIN, device_id, device, extract_device_name(device))
        if hasattr(registry, "async_get_or_create_from_info"):
            registered = registry.async_get_or_create_from_info(
                config_entry_id=entry_id, device_info=info
            )
        else:
            registered = registry.async_get_or_create(config_entry_id=entry_id, **info)
        hub_ids[device_id] = registered.id
    coordinator.alarm_hub_registry_ids = hub_ids


class MykoAlarmSensorEntity(CoordinatorEntity):
    """Share device identity, but never expose raw alarm/PIN configuration."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, device: dict[str, Any], key: str, name: str) -> None:
        super().__init__(coordinator)
        self._device_id = extract_device_id(device)
        self._state_key = key
        self._attr_unique_id = f"{self._device_id}_{key}"
        self._attr_name = name
        self._attr_device_info = build_device_info(
            DOMAIN, self._device_id, device, extract_device_name(device)
        )
        parent_id = alarm_parent_id(device, (coordinator.data or {}).get("devices", []))
        registry_id = getattr(coordinator, "alarm_hub_registry_ids", {}).get(parent_id)
        if registry_id:
            if "via_device_id" in getattr(DeviceInfo, "__annotations__", {}):
                if isinstance(self._attr_device_info, dict):
                    self._attr_device_info["via_device_id"] = registry_id
                else:
                    self._attr_device_info.via_device_id = registry_id
            else:
                self._attr_device_info["via_device"] = (DOMAIN, parent_id)

    @property
    def available(self) -> bool:
        device = device_for_device((self.coordinator.data or {}).get("devices"), self._device_id)
        return super().available and bool(device) and device.get("connected") is not False

    def _value(self) -> Any:
        return state_for_device(
            (self.coordinator.data or {}).get("states"), self._device_id
        ).get(self._state_key)
