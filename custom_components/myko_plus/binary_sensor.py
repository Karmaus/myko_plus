"""Read-only alarm contact, motion, tamper and bypass status."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alarm_sensor import MykoAlarmSensorEntity, alarm_device_type
from .const import DOMAIN
from .entity_helpers import extract_device_id, state_for_device


class MykoAlarmBinarySensor(MykoAlarmSensorEntity, BinarySensorEntity):
    def __init__(self, coordinator, device, key, name, device_class=None, diagnostic=False):
        super().__init__(coordinator, device, key, name)
        self._attr_device_class = device_class
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if key == "bypass":
            self._attr_icon = "mdi:shield-off-outline"

    @property
    def is_on(self) -> bool | None:
        value = self._value()
        # Absent/malformed readings must not look like a closed or safe sensor.
        return value if isinstance(value, bool) else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    data = coordinator.data or {}
    entities = []
    for device in data.get("devices", []):
        if not isinstance(device, dict) or not extract_device_id(device):
            continue
        kind = alarm_device_type(device)
        if kind not in ("ALARM_CONTACT", "ALARM_MOTION"):
            continue
        state = state_for_device(data.get("states"), extract_device_id(device))
        key, name, device_class = (
            ("contactState", "Contact", BinarySensorDeviceClass.OPENING)
            if kind == "ALARM_CONTACT"
            else ("motionState", "Motion", BinarySensorDeviceClass.MOTION)
        )
        descriptions = [
            (key, name, device_class, False),
            ("tamper", "Tamper", BinarySensorDeviceClass.TAMPER, True),
            ("bypass", "Bypassed", None, True),
        ]
        for key, name, device_class, diagnostic in descriptions:
            if key in state:
                entities.append(MykoAlarmBinarySensor(
                    coordinator, device, key, name, device_class, diagnostic
                ))
    async_add_entities(entities)
