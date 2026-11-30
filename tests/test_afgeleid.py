"""Onderhoud, accugarantie en tankbeurten."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from custom_components.toyotahomeassistant import trip_view
from custom_components.toyotahomeassistant.afgeleid import (
    accugarantie,
    onderhoud,
    tank_detecteer,
    tank_import,
    tank_overzicht,
)

from .conftest import make_trip

SERVICE = [
    {"serviceDate": "2020-05-15", "mileage": "10", "serviceCategory": "VDE", "serviceProvider": "Dealer"},
    {"serviceDate": "2025-05-06", "mileage": "54192", "serviceCategory": "HSC", "serviceProvider": "Garage"},
    {"serviceDate": "2026-04-29", "mileage": "65913", "serviceCategory": "HSC", "serviceProvider": "Garage"},
]


def test_onderhoud_tijd_en_intervallen() -> None:
    o = onderhoud(SERVICE, 70000, date(2026, 11, 30))
    assert o["laatste"]["datum"] == "2026-04-29" and o["km_sinds_laatste"] == 4087
    assert o["km_te_gaan"] == 15000 - 4087
    assert o["volgende"] == date(2027, 4, 29) and o["reden"] == "tijd"
    assert o["beurten"][-1]["km_sinds_vorige"] == 11721
    assert not o["te_laat"]


def test_onderhoud_km_eerder() -> None:
    # 14.000 km in 100 dagen: km-grens komt vóór de 12 maanden
    o = onderhoud(SERVICE, 65913 + 14000, date(2026, 4, 29) + timedelta(days=100))
    assert o["reden"] == "km" and o["dagen_te_gaan"] < 10


def test_onderhoud_te_laat() -> None:
    o = onderhoud(SERVICE, 66000, date(2027, 6, 1))
    assert o["te_laat"] and o["dagen_te_gaan"] < 0


def test_accugarantie_na_hsc() -> None:
    a = accugarantie(SERVICE, 70000, date(2026, 11, 30))
    assert a["eerste_registratie"] == "2020-05-15"
    assert a["geldig_tot"] == date(2027, 4, 29) and a["km_grens"] == 65913 + 15000
    assert a["geldig"] and a["uiterlijk"] == "2035-05-15"


def test_accugarantie_basis_en_max() -> None:
    a = accugarantie(SERVICE[:1], 20000, date(2022, 1, 1))
    assert a["geldig_tot"] == date(2025, 5, 15) and a["km_grens"] == 100000
    a = accugarantie([{"serviceDate": "2035-01-01", "mileage": "200000", "serviceCategory": "HSC"}],
                     200100, date(2035, 2, 1), "2020-05-15")
    assert a["geldig_tot"] == date(2035, 5, 15)


def test_tank_detectie_samenvoegen_en_verbruik() -> None:
    nu = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    rit = trip_view(make_trip("p", "2026-11-30T11:40:00Z", "2026-11-30T11:55:00Z", 12.0, 90, 3.0))
    tank: dict = {}
    assert not tank_detecteer(tank, 20, 70000, [], nu - timedelta(hours=5), 43)
    assert tank_detecteer(tank, 60, 70012, [rit], nu, 43)
    b = tank["beurten"][0]
    assert b["bron"] == "rit" and b["tijdstip"].startswith("2026-11-30T11:40")
    # meter loopt na: 2e sprong binnen 3 uur = zelfde beurt
    assert tank_detecteer(tank, 95, 70012, [rit], nu + timedelta(hours=1), 43)
    assert len(tank["beurten"]) == 1 and tank["beurten"][0]["naar_pct"] == 95
    assert tank["beurten"][0]["liter"] == round(75 / 100 * 43, 1)
    # volgende beurt 500 km later, peil 95 -> 25: 70% van 43 l over 500 km
    assert tank_detecteer(tank, 25, 70500, [], nu + timedelta(days=7), 43) is False
    assert tank_detecteer(tank, 90, 70512, [], nu + timedelta(days=7, hours=1), 43)
    o = tank_overzicht(tank, [], 43)
    assert o[1]["km_sinds_vorige"] == 500 and o[1]["verbruik"] == round(0.70 * 43 / 500 * 100, 2)


def test_tank_import_oude_template() -> None:
    tank: dict = {}
    n = tank_import(tank, {"laatste_pct": 88, "historie": [
        {"tijdstip": "2026-11-20T10:00:00+01:00", "van_pct": 20, "naar_pct": 90, "liter": 30.1, "km_stand": 69000},
        {"tijdstip": "2026-11-01T10:00:00+01:00", "van_pct": 15, "naar_pct": 95, "liter": 34.4, "km_stand": 68400},
    ]})
    assert n == 2 and tank["pct"] == 88.0
    assert tank["beurten"][0]["km_stand"] == 68400
    assert tank_import(tank, {"historie": [{"tijdstip": "2026-11-20T10:00:00+01:00"}]}) == 0
