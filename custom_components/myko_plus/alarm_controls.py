"""Conservative configuration writes for alarm peripherals."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .alarm_sensor import MykoAlarmSensorEntity, alarm_device_type
from .api import MykoApiError
from .entity_helpers import device_for_device, extract_device_id, state_for_device


class MykoAlarmControlEntity(MykoAlarmSensorEntity):
    _attr_entity_category = EntityCategory.CONFIG

    async def _async_set_value(self, value: Any) -> None:
        lock = getattr(self.coordinator, "_myko_alarm_settings_lock", None)
        if lock is None:
            lock = self.coordinator._myko_alarm_settings_lock = asyncio.Lock()
        async with lock:
            await self._async_write_value(value)

    async def _async_write_value(self, value: Any) -> None:
        # Never change monitoring configuration based on a stale armed state.
        await self.coordinator.async_refresh()
        if not self.available:
            raise HomeAssistantError("The Myko alarm sensor is unavailable.")
        data = self.coordinator.data or {}
        device = device_for_device(data.get("devices"), self._device_id)
        parents = device.get("parents")
        parent_ids = [part for part in parents.split(",") if part] if isinstance(parents, str) else []
        rfid = device.get("rfid")
        if len(parent_ids) != 1 or not isinstance(rfid, str) or not rfid:
            raise HomeAssistantError("The sensor's parent hub or radio identifier is unknown.")
        hub = device_for_device(data.get("devices"), parent_ids[0])
        if alarm_device_type(hub) != "ALARM_HUB":
            raise HomeAssistantError("The sensor's parent alarm hub was not found in this entry.")
        state = state_for_device(data.get("states"), extract_device_id(hub))
        raw = state.get("alarmState")
        if hub.get("connected") is False or type(raw) is not int or raw != 0:
            raise HomeAssistantError("Disarm the alarm before changing sensor settings.")
        current = self._value()
        if type(current) is not type(value):
            raise HomeAssistantError("The current Myko sensor setting is unknown or invalid.")
        if self._state_key == "armingMode" and current not in (0, 1, 2, 3):
            raise HomeAssistantError("The current Myko arming mode is unknown.")
        if current == value:
            return
        try:
            await self.coordinator.api.async_update_alarm_sensor_state(
                parent_ids[0], rfid, {self._state_key: value}
            )
        except MykoApiError:
            raise HomeAssistantError("The Myko sensor setting could not be changed.") from None
        # Acknowledgement can precede the cloud state update. Read, never resend.
        for attempt in range(6):
            if attempt:
                await asyncio.sleep(2)
            await self.coordinator.async_refresh()
            if self.available and type(self._value()) is type(value) and self._value() == value:
                return
        raise HomeAssistantError("Myko has not confirmed the sensor setting. Check its current state before retrying.")
