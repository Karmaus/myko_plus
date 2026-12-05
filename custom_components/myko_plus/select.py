"""Alarm sensor participation in Home/Away arming."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alarm_controls import MykoAlarmControlEntity
from .alarm_sensor import alarm_device_type
from .const import DOMAIN
from .entity_helpers import extract_device_id, state_for_device

# Myko+ DeviceStateArmingModeEnum, not the hub's alarmState enum.
ARMING_MODES = {"Away only": 0, "Home only": 1, "Home and Away": 2, "Never": 3}


class MykoAlarmArmingModeSelect(MykoAlarmControlEntity, SelectEntity):
    _attr_options = list(ARMING_MODES)
    _attr_icon = "mdi:shield-home-outline"

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "armingMode", "Arming mode")

    @property
    def current_option(self) -> str | None:
        value = self._value()
        if type(value) is int:
            return next((name for name, raw in ARMING_MODES.items() if raw == value), None)
        return None

    async def async_select_option(self, option: str) -> None:
        if option not in ARMING_MODES:
            raise HomeAssistantError("Invalid Myko arming mode.")
        await self._async_set_value(ARMING_MODES[option])


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    data = coordinator.data or {}
    async_add_entities([
        MykoAlarmArmingModeSelect(coordinator, device)
        for device in data.get("devices", [])
        if isinstance(device, dict) and extract_device_id(device)
        and alarm_device_type(device) in ("ALARM_CONTACT", "ALARM_MOTION")
        and "armingMode" in state_for_device(data.get("states"), extract_device_id(device))
    ])
