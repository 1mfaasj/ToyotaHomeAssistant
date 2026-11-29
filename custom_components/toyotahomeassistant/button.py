"""Knoppen: nu ophalen (beide namen van de oude integratie)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity

from .entity import ToyotaEntiteit


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: ANN001
    c = entry.runtime_data
    async_add_entities([
        Ophalen(c, "refresh_vehicle_status", "Toyota nu ophalen", "mdi:refresh-circle"),
        Ophalen(c, "refresh_recent_trips", "Toyota ritten ophalen", "mdi:refresh-auto"),
    ])


class Ophalen(ToyotaEntiteit, ButtonEntity):
    def __init__(self, c, sleutel, naam, icoon) -> None:  # noqa: ANN001
        super().__init__(c, "button", sleutel, naam, icoon)

    async def async_press(self) -> None:
        await self.coordinator.forceer()
