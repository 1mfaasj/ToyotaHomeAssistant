"""Config flow: e-mail/wachtwoord, of overnemen van de oude toyota-integratie."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback

from .api import ToyotaVerbinding
from .const import DOMAIN, OPTIE_STANDAARD

_LOGGER = logging.getLogger(__name__)


class ToyotaEigenFlow(ConfigFlow, domain=DOMAIN):
    """Instellen."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ToyotaOpties()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = (user_input.get("email") or "").strip()
            password = user_input.get("password") or ""
            if not email:
                oud = self.hass.config_entries.async_entries("toyota")
                if oud:
                    email = oud[0].data.get("email", "")
                    password = oud[0].data.get("password", "")
            if not email or not password:
                errors["base"] = "no_credentials"
            else:
                await self.async_set_unique_id(email.lower())
                self._abort_if_unique_id_configured()
                verb = ToyotaVerbinding(email, password)
                try:
                    await verb.login()
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("Toyota-login mislukt: %s", type(err).__name__)
                    errors["base"] = "invalid_auth"
                else:
                    return self.async_create_entry(
                        title="Toyota", data={"email": email, "password": password}
                    )
                finally:
                    await verb.close()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional("email"): str, vol.Optional("password"): str}
            ),
            errors=errors,
        )


class ToyotaOpties(OptionsFlow):
    """Tankinhoud en onderhoudsinterval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = {**OPTIE_STANDAARD, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required("tank_liter", default=o["tank_liter"]): vol.All(vol.Coerce(float), vol.Range(10, 150)),
                vol.Required("service_maanden", default=o["service_maanden"]): vol.All(vol.Coerce(int), vol.Range(1, 36)),
                vol.Required("service_km", default=o["service_km"]): vol.All(vol.Coerce(int), vol.Range(1000, 60000)),
            }),
        )
