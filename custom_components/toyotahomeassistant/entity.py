"""Basisentiteit: vaste entity_id toyota_<sleutel>, apparaat Corolla."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PREFIX


def apparaatnaam(v: dict) -> str:
    """Bijnaam uit de app, anders modellijn ("Corolla"); Toyota geeft soms het VIN als bijnaam."""
    nick = (v.get("nickName") or "").strip()
    if nick and nick != v.get("vin"):
        return nick
    lijn = (v.get("carlineName") or v.get("modelName") or "Toyota").strip()
    return lijn.split(" ")[0] or "Toyota"


class ToyotaEntiteit(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coord, platform: str, sleutel: str, naam: str, icoon: str | None = None) -> None:  # noqa: ANN001
        super().__init__(coord)
        self.sleutel = sleutel
        self.entity_id = f"{platform}.{PREFIX}_{sleutel}"
        self._attr_unique_id = f"{coord.vin}_{sleutel}"
        naam = naam.removeprefix("Toyota ")
        self._attr_name = naam[:1].upper() + naam[1:]
        if icoon:
            self._attr_icon = icoon
        v = coord.d.get("vehicle") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coord.vin)},
            name=apparaatnaam(v),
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
