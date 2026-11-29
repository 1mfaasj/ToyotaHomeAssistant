"""Config flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.toyotahomeassistant.const import DOMAIN

FLOW_API = "custom_components.toyotahomeassistant.config_flow.ToyotaVerbinding"
SETUP = "custom_components.toyotahomeassistant.async_setup_entry"


async def _start(hass: HomeAssistant):  # noqa: ANN202
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_met_gegevens(hass: HomeAssistant) -> None:
    with patch(FLOW_API) as api, patch(SETUP, return_value=True):
        api.return_value.login = AsyncMock()
        api.return_value.close = AsyncMock()
        r = await _start(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"email": "a@b.invalid", "password": "x"})
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["data"]["email"] == "a@b.invalid"


async def test_overnemen_van_oude_integratie(hass: HomeAssistant) -> None:
    MockConfigEntry(domain="toyota", data={"email": "oud@b.invalid", "password": "y"}).add_to_hass(hass)
    with patch(FLOW_API) as api, patch(SETUP, return_value=True):
        api.return_value.login = AsyncMock()
        api.return_value.close = AsyncMock()
        r = await _start(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["data"] == {"email": "oud@b.invalid", "password": "y"}


async def test_geen_gegevens(hass: HomeAssistant) -> None:
    r = await _start(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": "no_credentials"}


async def test_login_mislukt(hass: HomeAssistant) -> None:
    with patch(FLOW_API) as api:
        api.return_value.login = AsyncMock(side_effect=RuntimeError("401"))
        api.return_value.close = AsyncMock()
        r = await _start(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"email": "a@b.invalid", "password": "x"})
    assert r["errors"] == {"base": "invalid_auth"}
