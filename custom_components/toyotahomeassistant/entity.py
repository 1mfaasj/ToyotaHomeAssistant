"""Basisentiteit: vaste entity_id toyota_<sleutel>, apparaat Corolla."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PREFIX


class ToyotaEntiteit(CoordinatorEntity):
    _attr_has_entity_name = False

    def __init__(self, coord, platform: str, sleutel: str, naam: str, icoon: str | None = None) -> None:  # noqa: ANN001
        super().__init__(coord)
        self.sleutel = sleutel
        self.entity_id = f"{platform}.{PREFIX}_{sleutel}"
        self._attr_unique_id = f"{coord.vin}_{sleutel}"
        self._attr_name = naam
        if icoon:
            self._attr_icon = icoon
        v = coord.d.get("vehicle") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coord.vin)},
            name=v.get("nickName") or v.get("modelName") or "Toyota",
            manufacturer="Toyota",
            model=v.get("modelName"),
            model_id=v.get("katashikiCode"),
            serial_number=coord.vin,
        )

    @property
    def d(self) -> dict:
        return self.coordinator.d

    @property
    def available(self) -> bool:
        # Laatste goede gegevens blijven zichtbaar, ook als een ronde faalt.
        return bool(self.d.get("vehicle"))
