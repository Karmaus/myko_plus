"""Experimental alarm hub support inferred from Myko+ 3.2.1."""

from __future__ import annotations

from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import MykoApiError, MykoInvalidPinError
from .alarm_sensor import alarm_device_type, alarm_parent_id
from .const import DOMAIN
from .entity_helpers import (
    build_device_info,
    device_for_device,
    extract_device_id,
    extract_device_name,
    state_for_device,
)


def is_alarm_hub(device: dict[str, Any]) -> bool:
    """Use explicit model identifiers, never a user-assigned device name."""
    state = device.get("state")
    return any(device.get(key) == "ALARM_HUB" for key in ("model", "profile_name")) or (
        isinstance(state, dict) and state.get("deviceName") == "ALARM_HUB"
    )


def alarm_state_from_value(value: Any) -> AlarmControlPanelState | None:
    """Map the app's DeviceStateAlarmStateEnum without guessing unknown states."""
    if type(value) is not int:
        return None
    return {
        0: AlarmControlPanelState.DISARMED,
        1: AlarmControlPanelState.ARMING,
        2: AlarmControlPanelState.ARMING,
        3: AlarmControlPanelState.ARMED_AWAY,
        4: AlarmControlPanelState.ARMED_HOME,
        5: AlarmControlPanelState.TRIGGERED,
        6: AlarmControlPanelState.TRIGGERED,
        7: AlarmControlPanelState.TRIGGERED,
    }.get(value)


def alarm_trigger_source(devices: Any, hub_id: str, state: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve the observed type-8 sensor event, never infer from activity."""
    if type(state.get("alarmState")) is not int or state["alarmState"] not in (5, 6):
        return None
    event = state.get("event")
    if not isinstance(event, dict) or type(event.get("type")) is not int or event["type"] != 8:
        return None
    author = event.get("author")
    if not isinstance(author, str) or not author or not author.isascii() or not author.isdigit():
        return None
    if not isinstance(devices, list):
        return None
    matches = [
        device for device in devices
        if isinstance(device, dict)
        and extract_device_id(device)
        and alarm_device_type(device) in ("ALARM_CONTACT", "ALARM_MOTION")
        and alarm_parent_id(device, devices) == hub_id
        and isinstance(device.get("rfid"), str)
        and device["rfid"] == author
    ]
    return matches[0] if len(matches) == 1 else None


class MykoAlarmControlPanel(CoordinatorEntity, AlarmControlPanelEntity):
    _attr_code_format = CodeFormat.NUMBER
    _attr_code_arm_required = False
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME | AlarmControlPanelEntityFeature.ARM_AWAY
    )
    # Opt in for testing until cloud commands have been validated on hardware.
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator, device: dict[str, Any], entry_id: str | None = None) -> None:
        super().__init__(coordinator)
        self._device_id = extract_device_id(device)
        self._config_entry_id = entry_id
        self._attr_unique_id = self._device_id
        self._attr_name = extract_device_name(device)
        self._attr_device_info = build_device_info(
            DOMAIN, self._device_id, device, self._attr_name
        )

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        device = device_for_device((self.coordinator.data or {}).get("devices"), self._device_id)
        return bool(device) and device.get("connected") is not False

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        state = state_for_device((self.coordinator.data or {}).get("states"), self._device_id)
        return alarm_state_from_value(state.get("alarmState"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = state_for_device((self.coordinator.data or {}).get("states"), self._device_id)
        value = state.get("alarmState")
        source = alarm_trigger_source(
            (self.coordinator.data or {}).get("devices"), self._device_id, state
        )
        source_name = extract_device_name(source) if source else None
        if source and getattr(self, "hass", None) is not None:
            registry = dr.async_get(self.hass)
            identifier = (DOMAIN, extract_device_id(source))
            if self._config_entry_id and hasattr(registry, "async_get_device_by_identifier"):
                registered = registry.async_get_device_by_identifier(
                    identifier, config_entry_id=self._config_entry_id
                )
            else:
                registered = registry.async_get_device(identifiers={identifier})
            if registered is not None and registered.name_by_user:
                source_name = registered.name_by_user
        return {
            "myko_alarm_state": value if type(value) is int else None,
            "bypass_required": value == 8 if type(value) is int else None,
            "triggered_by": source_name,
            "myko_trigger_device_id": extract_device_id(source) if source else None,
            "myko_trigger_rfid": source.get("rfid") if source else None,
        }

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        await self._async_set_alarm_state(2)

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        await self._async_set_alarm_state(1)

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        if not isinstance(code, str) or not code.isascii() or not code.isdigit() or not 4 <= len(code) <= 8:
            raise HomeAssistantError("Disarming requires a PIN of 4 to 8 digits.")
        await self._async_set_alarm_state(0, code)

    async def _async_set_alarm_state(self, value: int, code: str | None = None) -> None:
        if not self.available:
            raise HomeAssistantError("The Myko alarm hub is unavailable.")
        try:
            if code is None:
                await self.coordinator.api.async_update_device_state(
                    self._device_id, {"alarmState": value}
                )
            else:
                await self.coordinator.api.async_update_secured_device_state(
                    self._device_id, code, {"alarmState": value}
                )
        except MykoInvalidPinError:
            raise HomeAssistantError("The alarm PIN was rejected.") from None
        except MykoApiError:
            raise HomeAssistantError("The Myko alarm command failed. State was not changed locally.") from None
        # A successful PATCH is not proof of arming/disarming; read cloud state.
        await self.coordinator.async_request_refresh()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([
        MykoAlarmControlPanel(coordinator, device, entry.entry_id)
        for device in (coordinator.data or {}).get("devices", [])
        if isinstance(device, dict) and extract_device_id(device) and is_alarm_hub(device)
    ])
