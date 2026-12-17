"""Dunne laag over pytoyoda's Controller: login + ruwe JSON-verzoeken.

Bewust geen pytoyoda-modellen: we bewaren de ruwe Toyota-antwoorden, zodat
velden die pytoyoda niet kent (coaching, processedIn, ...) niet verloren gaan.
Login gebruikt een gewone httpx-client i.p.v. hishel (die schrijft een
sqlite-cache in de werkmap van het proces).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import httpx
from pytoyoda.controller import Controller
from pytoyoda.utils.helpers import generate_hmac_sha256

# Sinds 16-12-2026 weigert de Toyota-gateway verzoeken zonder x-osname
# ("Missing required field: x-osname") en oude app-versies ("2.14.0 is not
# allowed"). pytoyoda 5.2.9 stuurt beide nog niet; upstream fix in afwachting:
# https://github.com/pytoyoda/pytoyoda/issues/378 (PR #379).
APP_VERSIE = "2.26.1"
OS_NAAM = "Android"


class _Controller(Controller):
    def _prepare_headers(self, *args: Any, **kwargs: Any) -> dict[str, str]:
        headers = super()._prepare_headers(*args, **kwargs)
        headers["x-appversion"] = APP_VERSIE
        headers["x-client-ref"] = generate_hmac_sha256(APP_VERSIE, self._uuid)
        headers["x-osname"] = OS_NAAM
        return headers

    @asynccontextmanager
    async def _get_http_client(self):  # noqa: ANN202
        ssl_ctx = await self._get_ssl_context()
        async with httpx.AsyncClient(timeout=self._timeout, verify=ssl_ctx) as c:
            yield c


class ToyotaVerbinding:
    """Eén ingelogde sessie (token wordt door pytoyoda ververst)."""

    def __init__(self, email: str, password: str) -> None:
        self._ctl = _Controller(username=email, password=password, brand="T", timeout=45)

    async def login(self) -> None:
        await self._ctl.login()

    async def get(self, endpoint: str, vin: str | None = None) -> dict[str, Any]:
        return await self._ctl.request_json("GET", endpoint, vin)

    async def close(self) -> None:
        await self._ctl.aclose()
