"""Binary sensors: gezondheid en rijden."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .entity import ToyotaEntiteit


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: ANN001
    c = entry.runtime_data
    async_add_entities([Gezondheid(c), Rijdt(c)])


class Gezondheid(ToyotaEntiteit, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "binary_sensor", "vehicle_health", "Toyota gezondheid", "mdi:car-wrench")

    @property
    def is_on(self) -> bool | None:
        h = self.d.get("health")
        return None if h is None else bool(h.get("warning"))

    @property
    def extra_state_attributes(self) -> dict:
        h = self.d.get("health") or {}
        return {"warnings": h.get("warning") or [], "last_updated": h.get("wnglastUpdTime")}


class Rijdt(ToyotaEntiteit, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.MOVING

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "binary_sensor", "driving", "Toyota rijdt", "mdi:car-arrow-right")

    @property
    def is_on(self) -> bool:
        return bool(self.d.get("rijdt"))

    @property
    def extra_state_attributes(self) -> dict:
        return {"note": "Aan als de km-stand steeg sinds de vorige ronde (elke 5 min); geen live signaal.",
                "km_gewijzigd": self.d.get("km_gewijzigd")}
