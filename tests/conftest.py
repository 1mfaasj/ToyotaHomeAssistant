"""Gedeelde fixtures: nep-Toyota-API met verzonnen gegevens."""

from __future__ import annotations

import copy
from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.toyotahomeassistant.const import DOMAIN

VIN = "JTTEST00000000001"


def make_trip(tid: str, start: str, eind: str, km: float, score: int, ev_km: float,
              ml: float = 500.0, behaviours: list | None = None) -> dict[str, Any]:
    return {
        "id": tid, "processedIn": 30, "category": 0,
        "summary": {"length": int(km * 1000), "duration": 600, "averageSpeed": 50.0,
                    "fuelConsumption": ml, "startLat": 52.0, "startLon": 5.0, "startTs": start,
                    "endLat": 52.1, "endLon": 5.1, "endTs": eind},
        "scores": {"global": score, "acceleration": score + 2, "braking": score - 2},
        "behaviours": behaviours or [],
        "hdc": {"evTime": 240, "evDistance": int(ev_km * 1000)},
    }


class NepApi:
    """Vervangt ToyotaVerbinding; antwoorden per endpoint-prefix."""

    def __init__(self, email: str = "", password: str = "") -> None:
        self.calls: list[str] = []
        self.fail: set[str] = set()
        self.trips: list[dict] = []
        self.km = 10000

    async def login(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def get(self, endpoint: str, vin: str | None = None) -> dict[str, Any]:
        pad = endpoint.split("?")[0]
        self.calls.append(pad)
        if pad in self.fail:
            raise RuntimeError(f"stuk: {pad}")
        if pad == "/v2/vehicle/guid":
            return {"payload": [{"vin": VIN, "brand": "T", "modelName": "Testmodel", "modelYear": "2020",
                                 "contractId": "ABCDEF12345", "features": {"telemetry": True, "x": False},
                                 "image": "https://example.invalid/auto.png"}]}
        if pad == "/v3/telemetry":
            return {"payload": {"odometer": {"value": self.km, "unit": "km"}, "fuelLevel": 55,
                                "timestamp": "2026-11-29T10:00:00Z"}}
        if pad == "/v1/location":
            return {"payload": {"vehicleLocation": {"latitude": 52.0, "longitude": 5.0,
                                                    "locationAcquisitionDatetime": "2026-11-29T10:00:00Z"}}}
        if pad == "/v1/vehiclehealth/status":
            return {"payload": {"warning": []}}
        if pad == "/v2/notification/history":
            return {"payload": [{"notifications": [{"message": "test"}]}]}
        if pad == "/v1/servicehistory/vehicle/summary":
            return {"payload": {"serviceHistories": [
                {"serviceDate": "2026-04-01", "mileage": "9000", "serviceCategory": "HSC", "serviceProvider": "Garage"},
                {"serviceDate": "2025-04-01", "mileage": "5000", "serviceCategory": "HSC", "serviceProvider": "Garage"},
            ]}}
        if pad == "/v1/trips":
            if "summary=true" in endpoint:
                return {"payload": {"trips": [], "summary": [{
                    "year": 2026, "month": 11,
                    "summary": {"length": 30000, "duration": 1800, "fuelConsumption": 1500.0},
                    "scores": {"global": 80}, "hdc": {"evTime": 600, "evDistance": 9000},
                    "histograms": [{"year": 2026, "month": 11, "day": 29,
                                    "summary": {"length": 30000, "duration": 1800, "fuelConsumption": 1500.0},
                                    "scores": {"global": 80}, "hdc": {"evTime": 600, "evDistance": 9000}}],
                }]}}
            return {"payload": {"trips": copy.deepcopy(self.trips),
                                "_metadata": {"pagination": {"nextOffset": None}}}}
        raise RuntimeError(f"onbekend endpoint {pad}")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Laat Home Assistant de custom integratie laden."""


@pytest.fixture
def nep_api() -> Generator[NepApi]:
    api = NepApi()
    api.trips = [
        make_trip("t1", "2026-11-29T08:00:00Z", "2026-11-29T08:10:00Z", 10.0, 90, 4.0,
                  behaviours=[{"type": "A", "good": True}, {"type": "B", "good": False}]),
        make_trip("t2", "2026-11-29T09:00:00Z", "2026-11-29T09:10:00Z", 20.0, 75, 5.0),
    ]
    with (
        patch("custom_components.toyotahomeassistant.ToyotaVerbinding", return_value=api),
        patch("custom_components.toyotahomeassistant.ToyotaCoordinator.import_statistics") as stats,
    ):
        api.stats = stats
        yield api


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="Toyota", unique_id="test@example.invalid",
                           data={"email": "test@example.invalid", "password": "geheim"})
