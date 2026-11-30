"""Binary sensors: gezondheid en rijden."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.util import dt as dt_util

from .afgeleid import accugarantie, onderhoud
from .entity import ToyotaEntiteit


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: ANN001
    c = entry.runtime_data
    async_add_entities([Gezondheid(c), Rijdt(c), OnderhoudInplannen(c), AccuVerloopt(c)])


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


def _km(d: dict):  # noqa: ANN202
    return ((d.get("telemetry") or {}).get("odometer") or {}).get("value")


class OnderhoudInplannen(ToyotaEntiteit, BinarySensorEntity):
    """Aan zodra de volgende beurt binnen 31 dagen valt (of over tijd is)."""

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "binary_sensor", "onderhoud_inplannen", "Toyota onderhoud inplannen", "mdi:calendar-alert")

    @property
    def is_on(self) -> bool | None:
        c = self.coordinator
        o = onderhoud(self.d.get("service") or [], _km(self.d), dt_util.now().date(),
                      c.optie("service_maanden"), c.optie("service_km"))
        return None if o is None else o["dagen_te_gaan"] <= 31


class AccuVerloopt(ToyotaEntiteit, BinarySensorEntity):
    """Aan als de accugarantie binnen 45 dagen (of 1.500 km) afloopt en nog te verlengen is."""

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "binary_sensor", "accugarantie_verloopt", "Toyota accugarantie verloopt",
                         "mdi:car-battery")

    @property
    def is_on(self) -> bool | None:
        a = accugarantie(self.d.get("service") or [], _km(self.d), dt_util.now().date(),
                         (self.d.get("vehicle") or {}).get("dateOfFirstUse"))
        if a is None or a["laatste_mogelijk"]:
            return None if a is None else False
        return a["dagen_te_gaan"] <= 45 or (a["km_te_gaan"] is not None and a["km_te_gaan"] <= 1500)
