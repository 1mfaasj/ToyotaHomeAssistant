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


class _Controller(Controller):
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
