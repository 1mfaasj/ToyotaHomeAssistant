"""Setup, entiteiten en robuustheid."""

from __future__ import annotations

from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.toyotahomeassistant.const import DOMAIN

from .conftest import NepApi, make_trip


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entiteiten(hass: HomeAssistant, config_entry: MockConfigEntry, nep_api: NepApi,
                          freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    assert hass.states.get("sensor.toyota_odometer").state == "10000"
    assert hass.states.get("sensor.toyota_fuel_level").state == "55"
    assert hass.states.get("device_tracker.toyota_parking_location").attributes["latitude"] == 52.0
    assert hass.states.get("binary_sensor.toyota_vehicle_health").state == "off"
    assert hass.states.get("sensor.toyota_notifications").state == "1"
    assert hass.states.get("sensor.toyota_last_service").state == "2026-04-01"
    assert hass.states.get("sensor.toyota_last_service_detail").attributes["services"][0]["odometer"] == 9000
    info = hass.states.get("sensor.toyota_vehicle_identify_number").attributes
    assert info["Contract_id"] == "******12345" and info["Features"] == {"telemetry": True}

    rt = hass.states.get("sensor.toyota_recent_trips")
    assert rt.state == "2" and rt.attributes["trips"][0]["id"] == "t2"
    assert hass.states.get("sensor.toyota_last_trip_score").state == "75"

    dag = hass.states.get("sensor.toyota_current_day_statistics")
    assert dag.state == "30.0" and dag.attributes["Hybrid_score"] == 80 and dag.attributes["EV_distance"] == 9.0

    vandaag = hass.states.get("sensor.toyota_ritscore_vandaag")
    assert vandaag.state == "80.0"  # (90*10 + 75*20) / 30
    assert [r["score"] for r in vandaag.attributes["ritten_lijst"]] == [90, 75]
    assert hass.states.get("sensor.toyota_ritten_logboek").state == "2"
    nep_api.stats.assert_called()


async def test_onderdeel_faalt_laatste_waarde_blijft(hass: HomeAssistant, config_entry: MockConfigEntry,
                                                     nep_api: NepApi, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    coord = config_entry.runtime_data
    nep_api.fail = {"/v1/location", "/v1/trips"}
    nep_api.km = 10050
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.toyota_odometer").state == "10050"
    assert hass.states.get("device_tracker.toyota_parking_location").attributes["latitude"] == 52.0
    assert hass.states.get("binary_sensor.toyota_driving").state == "on"
    assert "trips" in coord.d["fouten"] and "location" in coord.d["fouten"]
    assert hass.states.get("sensor.toyota_last_refresh_error_code").state != "none"


async def test_nieuwe_rit_na_rijden(hass: HomeAssistant, config_entry: MockConfigEntry, nep_api: NepApi,
                                    freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    coord = config_entry.runtime_data
    nep_api.trips.insert(0, make_trip("t3", "2026-11-29T11:40:00Z", "2026-11-29T11:55:00Z", 5.0, 99, 5.0))
    nep_api.km = 10005
    nep_api.calls.clear()
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert "/v1/trips" in nep_api.calls
    assert hass.states.get("sensor.toyota_last_trip_score").state == "99"
    assert hass.states.get("sensor.toyota_ritten_logboek").state == "3"


async def test_geen_ritten_ophalen_zonder_beweging(hass: HomeAssistant, config_entry: MockConfigEntry,
                                                   nep_api: NepApi, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    coord = config_entry.runtime_data
    coord.d["km_gewijzigd"] = "2026-11-29T09:00:00+00:00"  # lang geleden
    freezer.tick(300)
    nep_api.calls.clear()
    await coord.async_refresh()
    assert "/v1/trips" not in nep_api.calls
    assert "/v3/telemetry" in nep_api.calls


async def test_wacht_op_oude_integratie(hass: HomeAssistant, config_entry: MockConfigEntry,
                                        nep_api: NepApi) -> None:
    MockConfigEntry(domain="toyota", data={}).add_to_hass(hass)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_service_route(hass: HomeAssistant, config_entry: MockConfigEntry, nep_api: NepApi,
                             freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    res = await hass.services.async_call(DOMAIN, "get_trip_route", {"trip_id": "t1"},
                                         blocking=True, return_response=True)
    assert res["trip_id"] == "t1" and res["route"] == [] and res["start"] == {"lat": 52.0, "lon": 5.0}


async def test_service_ritten(hass: HomeAssistant, config_entry: MockConfigEntry, nep_api: NepApi,
                              freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    nep_api.trips[0]["behaviours"] = [{"type": "B", "lat": 52.05, "lon": 5.05, "ts": "2026-11-29T08:05:00Z"},
                                      {"type": "A", "lat": 52.02, "lon": 5.02, "ts": "2026-11-29T08:02:00Z"}]
    await _setup(hass, config_entry)
    res = await hass.services.async_call(DOMAIN, "get_trips", {}, blocking=True, return_response=True)
    assert [r["id"] for r in res["trips"]] == ["t1", "t2"]
    assert res["trips"][0]["tussenpunten"] == [{"lat": 52.02, "lon": 5.02}, {"lat": 52.05, "lon": 5.05}]
    res = await hass.services.async_call(DOMAIN, "get_trips",
                                         {"start": "2026-11-29T08:30:00Z", "end": "2026-11-30T00:00:00Z"},
                                         blocking=True, return_response=True)
    assert [r["id"] for r in res["trips"]] == ["t2"]


async def test_nieuwe_sensoren_v11(hass: HomeAssistant, config_entry: MockConfigEntry, nep_api: NepApi,
                                   freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00Z")
    await _setup(hass, config_entry)
    assert hass.states.get("sensor.toyota_ritten_vandaag").state == "2"
    assert hass.states.get("sensor.toyota_ritten_week").attributes["per_dag"] == {"2026-11-29": 2}
    o = hass.states.get("sensor.toyota_volgende_onderhoud")
    assert o.state == "2027-04-01" and o.attributes["km_sinds_laatste"] == 1000
    assert hass.states.get("binary_sensor.toyota_onderhoud_inplannen").state == "off"
    a = hass.states.get("sensor.toyota_accugarantie")
    assert a.attributes["km_grens"] == 100000 and a.attributes["geldig"] is True
    # tanken: peil springt van 55 naar 90
    coord = config_entry.runtime_data
    nep_api.km = 10010
    with patch.object(NepApi, "get", _met_peil(nep_api, 90)):
        await coord.async_refresh()
    await hass.async_block_till_done()
    t = hass.states.get("sensor.toyota_laatste_tankbeurt")
    assert t.attributes["aantal"] == 1 and t.attributes["van_pct"] == 55 and t.attributes["naar_pct"] == 90


def _met_peil(api: NepApi, pct: int):  # noqa: ANN202
    orig = NepApi.get

    async def get(self, endpoint: str, vin: str | None = None):  # noqa: ANN001, ANN202
        r = await orig(self, endpoint, vin)
        if endpoint.startswith("/v3/telemetry"):
            r["payload"]["fuelLevel"] = pct
        return r

    return get
