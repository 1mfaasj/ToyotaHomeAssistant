"""Sensoren Toyota (eigen). Namen/attributen zoals de oude integratie + extra's."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import aggregate, card_trip, parse_ts
from .afgeleid import accugarantie, onderhoud
from .const import RECENT_TRIPS
from .entity import ToyotaEntiteit


def _snake(s: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


def _hms(sec: float | None) -> str | None:
    if sec is None:
        return None
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _lokaal(ts: str | None):  # noqa: ANN202
    d = parse_ts(ts)
    return dt_util.as_local(d) if d else None


def _begin(periode: str) -> date:
    vandaag = dt_util.now().date()
    if periode == "day":
        return vandaag
    if periode == "week":
        return vandaag - timedelta(days=vandaag.weekday())
    if periode == "month":
        return vandaag.replace(day=1)
    return vandaag.replace(month=1, day=1)


def toyota_periode(d: dict, periode: str) -> tuple[float | None, dict]:
    """Toyota's eigen totalen (dag-/maandhistogrammen), vorm als oude integratie."""
    van, tot = _begin(periode), dt_util.now().date()
    if periode in ("day", "week"):
        items = [d["dagen"][k] for k in sorted(d["dagen"]) if van.isoformat() <= k <= tot.isoformat()]
    else:
        items = [d["maanden"][k] for k in sorted(d["maanden"])
                 if k >= van.isoformat()[:7] and k <= tot.isoformat()[:7]]
    lengte = sum((i.get("summary") or {}).get("length") or 0 for i in items)
    if not items or not lengte:
        return None, {"From_date": van.isoformat(), "To_date": tot.isoformat()}
    duur = sum((i.get("summary") or {}).get("duration") or 0 for i in items)
    ml = sum((i.get("summary") or {}).get("fuelConsumption") or 0 for i in items)
    ev_m = sum((i.get("hdc") or {}).get("evDistance") or 0 for i in items)
    ev_s = sum((i.get("hdc") or {}).get("evTime") or 0 for i in items)
    met = [i for i in items if (i.get("scores") or {}).get("global") is not None]
    w = sum((i.get("summary") or {}).get("length") or 0 for i in met)
    score = (round(sum(i["scores"]["global"] * ((i.get("summary") or {}).get("length") or 0) for i in met) / w, 1)
             if w else None)
    km = lengte / 1000
    return round(km, 1), {
        "Average_speed": round(km / (duur / 3600), 1) if duur else None,
        "Countries": [],
        "Duration": _hms(duur),
        "Hybrid_score": score,
        "Total_fuel_consumed": round(ml / 1000, 3),
        "Average_fuel_consumed": round(ml / 1000 / km * 100, 3) if km else None,
        "EV_distance": round(ev_m / 1000, 1),
        "EV_duration": _hms(ev_s),
        "EV_percentage": round(ev_m / lengte * 100, 1),
        "Fuel_distance": round((lengte - ev_m) / 1000, 1),
        "From_date": van.isoformat(),
        "To_date": tot.isoformat(),
    }


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: ANN001
    c = entry.runtime_data
    ents: list[SensorEntity] = [
        Waarde(c, "odometer", "Toyota kilometerstand", "mdi:counter",
               lambda d: ((d.get("telemetry") or {}).get("odometer") or {}).get("value"),
               unit="km", dc=SensorDeviceClass.DISTANCE, sc=SensorStateClass.TOTAL_INCREASING),
        Waarde(c, "fuel_level", "Toyota brandstofniveau", "mdi:gas-station",
               lambda d: (d.get("telemetry") or {}).get("fuelLevel"),
               unit="%", sc=SensorStateClass.MEASUREMENT),
        Waarde(c, "status_last_reported_by_car", "Toyota laatst gemeld door auto", "mdi:car-clock",
               lambda d: parse_ts((d.get("telemetry") or {}).get("timestamp")), dc=SensorDeviceClass.TIMESTAMP),
        Waarde(c, "last_successful_fetch", "Toyota laatst opgehaald", "mdi:clock-check-outline",
               lambda d: parse_ts(d.get("laatst_gelukt")), dc=SensorDeviceClass.TIMESTAMP),
        Waarde(c, "last_refresh_error", "Toyota laatste fout", "mdi:clock-alert-outline",
               lambda d: parse_ts((d.get("laatste_fout") or {}).get("op")), dc=SensorDeviceClass.TIMESTAMP,
               attrs=lambda d: {"onderdelen_met_fout": d.get("fouten") or {}}),
        Waarde(c, "last_refresh_error_code", "Toyota laatste foutmelding", "mdi:alert-outline",
               lambda d: ((d.get("laatste_fout") or {}).get("fout") or "none")[:250],
               attrs=lambda d: {"onderdeel": (d.get("laatste_fout") or {}).get("deel")}),
        Waarde(c, "vehicle_identify_number", "Toyota voertuiginfo", "mdi:car-info",
               lambda d: (d.get("vehicle") or {}).get("vin"), attrs=_info),
        Waarde(c, "last_service", "Toyota laatste onderhoud", "mdi:wrench-clock",
               lambda d: _date((_services(d) or [{}])[0].get("date")), dc=SensorDeviceClass.DATE,
               attrs=_laatste_service),
        Waarde(c, "last_service_detail", "Toyota onderhoudshistorie", "mdi:file-document-outline",
               lambda d: (_services(d) or [{}])[0].get("date"), attrs=lambda d: {"services": _services(d)}),
        Waarde(c, "notifications", "Toyota meldingen", "mdi:bell-outline",
               lambda d: len(d.get("notifications") or []), sc=SensorStateClass.MEASUREMENT,
               attrs=lambda d: {"latest": (d.get("notifications") or [])[:10]}),
        Waarde(c, "warning_lights", "Toyota waarschuwingslampjes", "mdi:car-tire-alert",
               lambda d: len((d.get("health") or {}).get("warning") or [])),
        RecentTrips(c),
        LaatsteRit(c),
        Logboek(c),
    ]
    for p, naam in (("day", "dag"), ("week", "week"), ("month", "maand"), ("year", "jaar")):
        ents.append(ToyotaPeriode(c, p, naam))
    ents.append(Waarde(c, "average_speed_week", "Toyota gemiddelde snelheid week", "mdi:speedometer",
                       lambda d: toyota_periode(d, "week")[1].get("Average_speed"),
                       unit="km/h", dc=SensorDeviceClass.SPEED, sc=SensorStateClass.MEASUREMENT))
    for p, naam in (("vandaag", "vandaag"), ("week", "deze week"), ("maand", "deze maand"), ("jaar", "dit jaar")):
        ents.append(RitPeriode(c, p, naam))
    for p, naam in (("vandaag", "vandaag"), ("week", "deze week"), ("maand", "deze maand")):
        ents.append(RittenAantal(c, p, naam))
    ents += [Onderhoud(c), Accugarantie(c), Tankbeurt(c)]
    async_add_entities(ents)


def _date(s: str | None):  # noqa: ANN202
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def _services(d: dict) -> list[dict]:
    out = []
    for s in d.get("service") or []:
        try:
            km = int(float(s.get("mileage"))) if s.get("mileage") not in (None, "") else None
        except ValueError:
            km = None
        out.append({
            "date": s.get("serviceDate"), "odometer": km, "category": s.get("serviceCategory"),
            "operations": s.get("operationsPerformed"), "notes": s.get("notes"),
            "provider": s.get("serviceProvider"), "dealer": None, "ro_number": s.get("roNumber"),
            "customer_created": s.get("customerCreatedRecord"),
        })
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    return out


def _laatste_service(d: dict) -> dict:
    s = _services(d)
    if not s:
        return {}
    return {"odometer": s[0]["odometer"], "service_category": s[0]["category"],
            "service_provider": s[0]["provider"], "customer_created_record": s[0]["customer_created"],
            "service_count": len(s)}


def _info(d: dict) -> dict:
    v = d.get("vehicle") or {}
    contract = v.get("contractId") or ""

    def vlag(x: Any) -> dict:
        return {_snake(k): b for k, b in (x or {}).items() if b} if isinstance(x, dict) else {}

    return {
        "Contract_id": ("*" * max(len(contract) - 5, 0) + contract[-5:]) if contract else None,
        "Katashiki_code": v.get("katashikiCode"), "ASI_code": v.get("asiCode"),
        "Brand": "Toyota" if v.get("brand") == "T" else v.get("brand"),
        "Car_line_name": v.get("carlineName"), "Car_model_year": v.get("modelYear"),
        "Car_model_name": v.get("modelName"), "Color": v.get("color"),
        "Generation": v.get("generation"), "Head_unit": (v.get("headUnit") or {}).get("mobilePlatformCode")
        if isinstance(v.get("headUnit"), dict) else v.get("headUnit"),
        "Manufactured_date": v.get("manufacturedDate"), "Date_of_first_use": v.get("dateOfFirstUse"),
        "Transmission_type": v.get("transmissionType"), "Fuel_type": v.get("fuelType"),
        "EV_vehicle": v.get("evVehicle"), "Image": v.get("image"),
        "Features": vlag(v.get("features")),
        "Extended_capabilities": vlag(v.get("extendedCapabilities")),
        "Remote_service_capabilities": vlag(v.get("remoteServiceCapabilities")),
    }


class Waarde(ToyotaEntiteit, SensorEntity):
    def __init__(self, c, sleutel, naam, icoon, fn, unit=None, dc=None, sc=None, attrs=None) -> None:  # noqa: ANN001, PLR0913
        super().__init__(c, "sensor", sleutel, naam, icoon)
        self._fn, self._attrs = fn, attrs
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = dc
        self._attr_state_class = sc

    @property
    def native_value(self):  # noqa: ANN201
        return self._fn(self.d)

    @property
    def extra_state_attributes(self) -> dict | None:
        return self._attrs(self.d) if self._attrs else None


class _Middernacht(ToyotaEntiteit, SensorEntity):
    """Periodesensoren: om 00:00 opnieuw schrijven (nieuwe dag/week/maand)."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def _tick(_now) -> None:  # noqa: ANN001
            self.async_write_ha_state()

        self.async_on_remove(async_track_time_change(self.hass, _tick, hour=0, minute=0, second=5))


class ToyotaPeriode(_Middernacht):
    """current_<periode>_statistics: Toyota's eigen totalen."""

    _attr_native_unit_of_measurement = "km"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, c, periode: str, naam: str) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", f"current_{periode}_statistics", f"Toyota statistiek {naam}", "mdi:history")
        self.periode = periode

    @property
    def native_value(self):  # noqa: ANN201
        return toyota_periode(self.d, self.periode)[0]

    @property
    def extra_state_attributes(self) -> dict:
        return toyota_periode(self.d, self.periode)[1]


class RecentTrips(ToyotaEntiteit, SensorEntity):
    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "recent_trips", "Toyota recente ritten", "mdi:map-marker-path")

    def _laatste(self) -> list[dict]:
        trips = sorted(self.d["trips"].values(), key=lambda t: (t.get("summary") or {}).get("startTs") or "",
                       reverse=True)
        return trips[:RECENT_TRIPS]

    @property
    def native_value(self) -> int:
        return len(self._laatste())

    @property
    def extra_state_attributes(self) -> dict:
        trips = [card_trip(t) for t in self._laatste()]
        label = None
        if trips:
            st = _lokaal(trips[0]["start_ts"])
            km = (trips[0]["stats"]["distance_m"] or 0) / 1000
            label = f"{st:%d-%m %H:%M} · {km:.1f} km" if st else None
        return {"trips": trips, "last_trip_label": label, "source": "toyotahomeassistant"}


class LaatsteRit(ToyotaEntiteit, SensorEntity):
    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "last_trip_score", "Toyota laatste rit score", "mdi:steering")

    def _rit(self) -> dict | None:
        v = self.coordinator.views()
        return v[-1] if v else None

    @property
    def native_value(self):  # noqa: ANN201
        r = self._rit()
        return r["score"] if r else None

    @property
    def extra_state_attributes(self) -> dict:
        r = self._rit()
        if not r:
            return {}
        st = _lokaal(r["start"])
        # oude sleutels (start_ts/end_ts/distance_m/acceleration/braking/score) + alles van de rit
        return {"start_ts": r["start"], "end_ts": r["eind"], "distance_m": round(r["km"] * 1000),
                "acceleration": r["optrekken"], "braking": r["remmen"],
                "start_lokaal": f"{st:%d-%m %H:%M}" if st else None, **r}


class RitPeriode(_Middernacht):
    """Ritscore per periode, berekend uit de losse ritten (km-gewogen)."""

    def __init__(self, c, periode: str, naam: str) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", f"ritscore_{periode}", f"Toyota ritscore {naam}", "mdi:steering")
        self.periode = periode

    def _ritten(self) -> tuple[date, list[dict]]:
        p = {"vandaag": "day", "week": "week", "maand": "month", "jaar": "year"}[self.periode]
        van = _begin(p)
        return van, [v for v in self.coordinator.views() if (s := _lokaal(v["start"])) and s.date() >= van]

    @property
    def native_value(self):  # noqa: ANN201
        return aggregate(self._ritten()[1])["score"]

    @property
    def extra_state_attributes(self) -> dict:
        van, ritten = self._ritten()
        attrs: dict[str, Any] = {**aggregate(ritten), "vanaf": van.isoformat()}
        if self.periode == "vandaag":
            attrs["ritten_lijst"] = [
                {"id": v["id"], "tijd": f"{_lokaal(v['start']):%H:%M}", "eind": f"{_lokaal(v['eind']):%H:%M}"
                 if v["eind"] else None, "km": round(v["km"], 1), "min": round(v["duur_s"] / 60),
                 "score": v["score"], "optrekken": v["optrekken"], "remmen": v["remmen"],
                 "constante_snelheid": v["constante_snelheid"], "ev_pct": v["ev_pct_afstand"],
                 "l_100km": v["l_100km"]}
                for v in ritten
            ]
            h = self.coordinator.d["dagen"].get(van.isoformat()) or {}
            attrs["toyota_dagscore"] = (h.get("scores") or {}).get("global")
        else:
            per: dict[str, list] = {}
            lengte = 7 if self.periode == "jaar" else 10  # jaar: per maand (attribuut klein houden)
            for v in ritten:
                per.setdefault(f"{_lokaal(v['start']).date()}"[:lengte], []).append(v)
            attrs["per_maand" if self.periode == "jaar" else "per_dag"] = [
                {"datum": k, **{x: a[x] for x in ("ritten", "km", "score", "ev_pct_afstand", "l_100km")}}
                for k, a in ((k, aggregate(vs)) for k, vs in sorted(per.items()))
            ]
        return attrs


class Logboek(ToyotaEntiteit, SensorEntity):
    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "ritten_logboek", "Toyota ritten-logboek", "mdi:notebook-outline")

    @property
    def native_value(self) -> int:
        return len(self.d["trips"])

    @property
    def extra_state_attributes(self) -> dict:
        v = self.coordinator.views()
        return {"eerste_rit": v[0]["start"] if v else None, "laatste_rit": v[-1]["start"] if v else None,
                "totaal": aggregate(v),
                "laatst_ritten_opgehaald": self.d["t"].get("trips")}


def _periode_ritten(c, periode: str) -> tuple[date, list[dict]]:  # noqa: ANN001
    p = {"vandaag": "day", "week": "week", "maand": "month", "jaar": "year"}[periode]
    van = _begin(p)
    return van, [v for v in c.views() if (s := _lokaal(v["start"])) and s.date() >= van]


class RittenAantal(_Middernacht):
    """Aantal ritten in de periode (LTS: toyotahomeassistant:ritten, of deze sensor)."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "ritten"

    def __init__(self, c, periode: str, naam: str) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", f"ritten_{periode}", f"Toyota ritten {naam}", "mdi:counter")
        self.periode = periode

    @property
    def native_value(self) -> int:
        return len(_periode_ritten(self.coordinator, self.periode)[1])

    @property
    def extra_state_attributes(self) -> dict:
        van, ritten = _periode_ritten(self.coordinator, self.periode)
        a = aggregate(ritten)
        attrs: dict[str, Any] = {"vanaf": van.isoformat(), "km": a["km"],
                                 "km_per_rit": round(a["km"] / a["ritten"], 1) if a["ritten"] else None,
                                 "rijtijd_min": a["duur_min"]}
        if self.periode != "vandaag":
            dagen = (dt_util.now().date() - van).days + 1
            attrs["ritten_per_dag"] = round(a["ritten"] / dagen, 1)
            per: dict[str, int] = {}
            for v in ritten:
                k = f"{_lokaal(v['start']).date()}"
                per[k] = per.get(k, 0) + 1
            attrs["per_dag"] = per
        return attrs


def _iso(x: Any) -> Any:
    return x.isoformat() if isinstance(x, date) else x


class Onderhoud(_Middernacht):
    """Volgende beurt (tijd of km, wat eerst komt) + historie met intervallen."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "volgende_onderhoud", "Toyota volgende onderhoud", "mdi:wrench-clock")

    def _o(self) -> dict | None:
        c = self.coordinator
        km = ((self.d.get("telemetry") or {}).get("odometer") or {}).get("value")
        return onderhoud(self.d.get("service") or [], km, dt_util.now().date(),
                         c.optie("service_maanden"), c.optie("service_km"))

    @property
    def native_value(self) -> date | None:
        o = self._o()
        return o["volgende"] if o else None

    @property
    def extra_state_attributes(self) -> dict:
        o = self._o()
        if not o:
            return {}
        la = o["laatste"]
        return {
            "dagen_te_gaan": o["dagen_te_gaan"], "km_te_gaan": o["km_te_gaan"], "reden": o["reden"],
            "te_laat": o["te_laat"],
            "laatste_beurt": la["datum"], "laatste_km": la["km"], "laatste_garage": la["garage"],
            "km_sinds_laatste": o["km_sinds_laatste"],
            "km_per_jaar": o["km_per_jaar"], "km_per_jaar_totaal": o["km_per_jaar_totaal"],
            "interval": o["interval"],
            # zoals de oude template-sensor: "29-04-2026": "65.913 km · onderhoud · Mengelers"
            "beurten": {
                f"{b['datum'][8:10]}-{b['datum'][5:7]}-{b['datum'][:4]}":
                    (f"{b['km']:,}".replace(",", ".") + " km" if b["km"] is not None else "? km")
                    + f" · {b['soort']} · {b['garage']}"
                for b in reversed(o["beurten"])
            },
            "historie": list(reversed(o["beurten"])),
        }


class Accugarantie(_Middernacht):
    """Hybride-accugarantie: verwacht einde (datum of km-grens, wat eerst komt)."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "accugarantie", "Toyota accugarantie hybride", "mdi:car-battery")

    def _a(self) -> dict | None:
        km = ((self.d.get("telemetry") or {}).get("odometer") or {}).get("value")
        return accugarantie(self.d.get("service") or [], km, dt_util.now().date(),
                            (self.d.get("vehicle") or {}).get("dateOfFirstUse"))

    @property
    def native_value(self) -> date | None:
        a = self._a()
        return a["verwacht_einde"] if a else None

    @property
    def extra_state_attributes(self) -> dict:
        a = self._a()
        return {k: _iso(v) for k, v in a.items()} if a else {}


class Tankbeurt(ToyotaEntiteit, SensorEntity):
    """Laatste tankbeurt; attribuut historie = laatste 20, alles staat in .storage + LTS."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, c) -> None:  # noqa: ANN001
        super().__init__(c, "sensor", "laatste_tankbeurt", "Toyota laatste tankbeurt", "mdi:gas-station")

    @property
    def native_value(self):  # noqa: ANN201
        b = self.coordinator.tankbeurten()
        return parse_ts(b[-1]["tijdstip"]) if b else None

    @property
    def extra_state_attributes(self) -> dict:
        alle = self.coordinator.tankbeurten()
        if not alle:
            return {"aantal": 0, "historie": [], "tank_liter": self.coordinator.optie("tank_liter")}
        la = alle[-1]
        verbruik = [b["verbruik"] for b in alle if b.get("verbruik")]
        jaar = str(dt_util.now().year)
        return {
            **{k: la.get(k) for k in ("datum", "tijd", "van_pct", "naar_pct", "liter", "km_stand",
                                      "km_sinds_vorige", "dagen_sinds_vorige", "verbruik",
                                      "verbruik_ritten", "bron")},
            "latitude_pomp": la.get("lat"), "longitude_pomp": la.get("lon"),
            "aantal": len(alle),
            "liter_dit_jaar": round(sum(b.get("liter") or 0 for b in alle if b["datum"].startswith(jaar)), 1),
            "gem_verbruik": round(sum(verbruik) / len(verbruik), 2) if verbruik else None,
            "gem_km_per_tank": round(sum(b["km_sinds_vorige"] for b in alle if b.get("km_sinds_vorige"))
                                     / max(1, len([b for b in alle if b.get("km_sinds_vorige")])))
            if any(b.get("km_sinds_vorige") for b in alle) else None,
            "tank_liter": self.coordinator.optie("tank_liter"),
            "historie": [{k: v for k, v in b.items() if k != "gezien"} for b in reversed(alle[-20:])],
        }
