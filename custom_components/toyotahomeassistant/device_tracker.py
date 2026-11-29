"""Laatste parkeerplek."""

from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity

from .entity import ToyotaEntiteit


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: ANN001
    async_add_entities([Parkeerplek(entry.runtime_data)])


class Parkeerplek(ToyotaEntiteit, TrackerEntity):
    _attr_source_type = SourceType.GPS

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "device_tracker", "parking_location", "Toyota parkeerplek", "mdi:map-marker")

    def _loc(self) -> dict:
        return (self.d.get("location") or {}).get("vehicleLocation") or {}

    @property
    def latitude(self) -> float | None:
        return self._loc().get("latitude")

    @property
    def longitude(self) -> float | None:
        return self._loc().get("longitude")

    @property
    def location_accuracy(self) -> float:
        return 0

    @property
    def entity_picture(self) -> str | None:
        return (self.d.get("vehicle") or {}).get("image")

    @property
    def extra_state_attributes(self) -> dict:
        return {"geparkeerd_sinds": self._loc().get("locationAcquisitionDatetime")}
