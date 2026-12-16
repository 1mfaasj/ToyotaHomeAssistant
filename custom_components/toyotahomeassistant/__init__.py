"""Toyota (eigen): vervangt de community-integratie `toyota` voor de Corolla.

- Eén poll-ronde per 5 min: telemetrie (km-stand, brandstof), parkeerplek,
  gezondheid. Ritten worden opgehaald zodra de km-stand veranderde (tot 60
  min daarna, Toyota verwerkt ritten met minuten vertraging) en anders elk
  half uur; meldingen elk half uur, voertuiginfo + onderhoud elke 6 uur.
- Elk onderdeel faalt los; de laatste goede gegevens blijven staan en worden
  bewaard in .storage/toyotahomeassistant.data (ook na herstart direct beschikbaar).
- ALLE ritten worden ruw bewaard (logboek) en als long-term statistics
  (extern, toyotahomeassistant:*) geïmporteerd op het uur waarin de rit begon.
- Tankbeurten (sprong in het brandstofpeil) worden permanent bijgehouden,
  ook als long-term statistics (getankte liters, verbruik per tankbeurt).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .afgeleid import tank_detecteer, tank_import, tank_overzicht, tank_verfijn
from .api import ToyotaVerbinding
from .const import (
    DOMAIN,
    LOOKBACK_DAGEN,
    OPTIE_STANDAARD,
    SCAN_MINUTEN,
    TRIPS_ENDPOINT,
)

_LOGGER = logging.getLogger(__name__)
_PYTOYODA = logging.getLogger("pytoyoda")


def _loguru_naar_hass(bericht) -> None:  # noqa: ANN001
    rec = bericht.record
    _PYTOYODA.log(rec["level"].no, "%s", str(rec["message"])[:500])


# pytoyoda logt via loguru, standaard ALLES (ook DEBUG met volledige
# verzoeken/antwoorden incl. locaties) naar stderr. Alleen waarschuwingen
# en fouten doorgeven aan de HA-logging.
try:
    from loguru import logger as _loguru

    _loguru.remove()
    _loguru.add(_loguru_naar_hass, level="WARNING")
except ImportError:  # pragma: no cover
    pass

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.DEVICE_TRACKER, Platform.BUTTON]


# --------------------------------------------------------------------------- ritten


def parse_ts(s: str | None) -> datetime | None:
    return dt_util.parse_datetime(s) if s else None


def trip_view(raw: dict) -> dict:
    """Ruwe Toyota-rit -> vlakke weergave (km, l, s)."""
    s = raw.get("summary") or {}
    sc = raw.get("scores") or {}
    hdc = raw.get("hdc") or {}
    km = (s.get("length") or 0) / 1000
    ev_km = min((hdc.get("evDistance") or 0) / 1000, km)
    liter = (s.get("fuelConsumption") or 0) / 1000
    duur = s.get("duration") or 0
    ev_s = min(hdc.get("evTime") or 0, duur) if duur else (hdc.get("evTime") or 0)
    # Coaching-momenten. A/B/C afgeleid uit de cijfers (niet gedocumenteerd):
    # A = optrekken, B = remmen, C = constante snelheid.
    coach = {"optrekken": [0, 0], "remmen": [0, 0], "constant": [0, 0]}
    naam = {"A": "optrekken", "B": "remmen", "C": "constant"}
    for b in raw.get("behaviours") or []:
        k = naam.get(b.get("type"))
        if k:
            coach[k][0 if b.get("good") else 1] += 1
    return {
        "id": str(raw.get("id")),
        "start": s.get("startTs"),
        "eind": s.get("endTs"),
        "km": round(km, 2),
        "duur_s": duur,
        "gem_kmh": s.get("averageSpeed"),
        "liter": round(liter, 3),
        "l_100km": round(liter / km * 100, 2) if km >= 0.5 else None,
        "ev_km": round(ev_km, 2),
        "benzine_km": round(km - ev_km, 2),
        "ev_s": ev_s,
        "ev_pct_afstand": round(ev_km / km * 100, 1) if km else None,
        "ev_pct_tijd": round(ev_s / duur * 100, 1) if duur else None,
        "score": sc.get("global"),
        "optrekken": sc.get("acceleration"),
        "remmen": sc.get("braking"),
        "constante_snelheid": sc.get("constantSpeed"),
        "coaching_goed": {k: v[0] for k, v in coach.items() if sum(v)},
        "coaching_slecht": {k: v[1] for k, v in coach.items() if sum(v)},
        "nachtrit": s.get("nightTrip"),
        "van": [s.get("startLat"), s.get("startLon")],
        "naar": [s.get("endLat"), s.get("endLon")],
    }


def aggregate(views: list[dict]) -> dict:
    """Totalen; scores = km-gewogen gemiddelde (zo rekent Toyota ook)."""
    km = sum(v["km"] for v in views)
    ev = sum(v["ev_km"] for v in views)
    liter = sum(v["liter"] for v in views)
    duur = sum(v["duur_s"] for v in views)
    ev_s = sum(v["ev_s"] for v in views)
    met = [v for v in views if v["score"] is not None]

    def wavg(key: str) -> float | None:
        m = [v for v in met if v[key] is not None]
        w = sum(max(v["km"], 0.01) for v in m)
        return round(sum(v[key] * max(v["km"], 0.01) for v in m) / w, 1) if m else None

    def rit(v: dict | None) -> dict | None:
        return {"start": v["start"], "km": round(v["km"], 1), "score": v["score"]} if v else None

    beste = max(met, key=lambda v: (v["score"], v["km"]), default=None)
    slechtste = min(met, key=lambda v: (v["score"], -v["km"]), default=None)
    return {
        "ritten": len(views),
        "km": round(km, 1),
        "ev_km": round(ev, 1),
        "benzine_km": round(km - ev, 1),
        "ev_pct_afstand": round(ev / km * 100, 1) if km else None,
        "ev_pct_tijd": round(ev_s / duur * 100, 1) if duur else None,
        "liter": round(liter, 2),
        "l_100km": round(liter / km * 100, 2) if km >= 1 else None,
        "duur_min": round(duur / 60),
        "score": wavg("score"),
        "optrekken": wavg("optrekken"),
        "remmen": wavg("remmen"),
        "constante_snelheid": wavg("constante_snelheid"),
        "beste_rit": beste["score"] if beste else None,
        "slechtste_rit": slechtste["score"] if slechtste else None,
        "beste_rit_info": rit(beste),  # start (UTC), km, score
        "slechtste_rit_info": rit(slechtste),
    }


def card_trip(raw: dict) -> dict:
    """Vorm van de oude integratie (attribuut trips van recent_trips)."""
    s = raw.get("summary") or {}
    hdc = raw.get("hdc") or {}
    sc = raw.get("scores") or {}
    return {
        "id": str(raw.get("id")),
        "source": "toyotahomeassistant",
        "activity_type": "drive",
        "start_ts": s.get("startTs"),
        "end_ts": s.get("endTs"),
        "start": {"lat": s.get("startLat"), "lon": s.get("startLon")},
        "end": {"lat": s.get("endLat"), "lon": s.get("endLon")},
        "stats": {
            "distance_m": s.get("length"),
            "duration_s": s.get("duration"),
            "average_speed_kmh": s.get("averageSpeed"),
            "fuel_consumption_ml": s.get("fuelConsumption"),
            "ev_time_s": hdc.get("evTime"),
            "ev_distance_m": hdc.get("evDistance"),
        },
        "scores": {
            "global": sc.get("global"),
            "acceleration": sc.get("acceleration"),
            "braking": sc.get("braking"),
            "advice": sc.get("advice"),
            "constantSpeed": sc.get("constantSpeed"),
        },
        "route_point_count": len(raw.get("route") or []),
    }


# --------------------------------------------------------------------------- coordinator


class ToyotaCoordinator(DataUpdateCoordinator[dict]):
    """Haalt alles op en houdt de laatste goede gegevens vast."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=timedelta(minutes=SCAN_MINUTEN)
        )
        self.entry = entry
        self.api = ToyotaVerbinding(entry.data["email"], entry.data["password"])
        self.store: Store = Store(hass, 1, f"{DOMAIN}.data")
        self.d: dict[str, Any] = {}
        self._forceer = False
        self._stats_dirty = True

    # -- opslag
    async def async_load(self) -> None:
        self.d = await self.store.async_load() or {}
        self.d.setdefault("trips", {})
        self.d.setdefault("dagen", {})
        self.d.setdefault("maanden", {})
        self.d.setdefault("t", {})
        self.d.setdefault("fouten", {})
        self.d.setdefault("tank", {})

    def _save(self) -> None:
        self.store.async_delay_save(lambda: self.d, 10)

    # -- helpers
    def optie(self, naam: str) -> Any:
        return self.entry.options.get(naam, OPTIE_STANDAARD[naam])

    def tankbeurten(self) -> list[dict]:
        return tank_overzicht(self.d["tank"], self.views(), self.optie("tank_liter"))

    def _tank_import(self) -> None:
        """Eenmalig: historie van de oude template-sensor (packages/toyota.yaml) overnemen."""
        if self.d["tank"].get("geimporteerd"):
            return
        st = self.hass.states.get("sensor.toyota_laatst_getankt")
        if st is None or not st.attributes.get("historie"):
            return
        n = tank_import(self.d["tank"], dict(st.attributes))
        self.d["tank"]["geimporteerd"] = dt_util.utcnow().isoformat()
        self._stats_dirty = True
        _LOGGER.info("Toyota: %d tankbeurt(en) overgenomen uit sensor.toyota_laatst_getankt", n)

    @property
    def vin(self) -> str | None:
        return (self.d.get("vehicle") or {}).get("vin")

    def views(self) -> list[dict]:
        out = [trip_view(t) for t in self.d["trips"].values()]
        out.sort(key=lambda v: v["start"] or "")
        return out

    def _verlopen(self, deel: str, minuten: float) -> bool:
        t = parse_ts(self.d["t"].get(deel))
        return t is None or dt_util.utcnow() - t >= timedelta(minutes=minuten)

    def _ok(self, deel: str) -> None:
        self.d["t"][deel] = dt_util.utcnow().isoformat()
        self.d["fouten"].pop(deel, None)

    def _fout(self, deel: str, err: Exception) -> None:
        tekst = f"{type(err).__name__}: {err}"[:300]
        self.d["fouten"][deel] = {"op": dt_util.utcnow().isoformat(), "fout": tekst}
        self.d["laatste_fout"] = {"op": dt_util.utcnow().isoformat(), "deel": deel, "fout": tekst}
        _LOGGER.warning("Toyota %s ophalen mislukt: %s", deel, tekst)
        if "401" in tekst or "Unauthorized" in tekst:
            # Token weggooien; volgende verzoek logt opnieuw in.
            ctl = self.api._ctl  # noqa: SLF001
            ctl._token_info = None  # noqa: SLF001
            ctl._TOKEN_CACHE.pop(ctl._username, None)  # noqa: SLF001

    async def forceer(self) -> None:
        self._forceer = True
        await self.async_refresh()

    # -- ophalen per onderdeel
    async def _vehicle(self) -> None:
        r = await self.api.get("/v2/vehicle/guid")
        lijst = r.get("payload") or []
        if not lijst:
            raise UpdateFailed("Geen voertuigen in account")
        self.d["vehicle"] = next((v for v in lijst if v.get("vin") == self.vin), lijst[0])

    async def _trips(self) -> int:
        today = dt_util.utcnow().date()
        if self.d["trips"]:
            laatste = max((t.get("summary") or {}).get("startTs") or "" for t in self.d["trips"].values())
            van = (parse_ts(laatste) or dt_util.utcnow()).date() - timedelta(days=1)
        else:
            van = today - timedelta(days=LOOKBACK_DAGEN)
        offset, nieuw = 0, 0
        for _ in range(40):
            r = await self.api.get(TRIPS_ENDPOINT.format(f=van, t=today, s="false", l=50, o=offset), self.vin)
            p = r.get("payload") or {}
            for t in p.get("trips") or []:
                tid = str(t.get("id"))
                if tid not in self.d["trips"]:
                    nieuw += 1
                    self._stats_dirty = True
                elif self.d["trips"][tid] != t:
                    self._stats_dirty = True
                self.d["trips"][tid] = t
            nxt = ((p.get("_metadata") or {}).get("pagination") or {}).get("nextOffset")
            if not nxt or nxt <= offset:
                break
            offset = nxt
        if nieuw:
            _LOGGER.info("Toyota: %d nieuwe rit(ten), totaal %d", nieuw, len(self.d["trips"]))
        return nieuw

    async def _samenvatting(self) -> None:
        """Toyota's eigen dag/maandtotalen (dit jaar + lopende week)."""
        nu = dt_util.now()
        today = dt_util.utcnow().date()
        van = min(nu.date().replace(month=1, day=1), nu.date() - timedelta(days=nu.weekday()))
        r = await self.api.get(TRIPS_ENDPOINT.format(f=van, t=today, s="true", l=1, o=0), self.vin)
        for m in (r.get("payload") or {}).get("summary") or []:
            hist = m.get("histograms") or []
            self.d["maanden"][f"{m['year']:04d}-{m['month']:02d}"] = {k: v for k, v in m.items() if k != "histograms"}
            for h in hist:
                self.d["dagen"][f"{h['year']:04d}-{h['month']:02d}-{h['day']:02d}"] = h

    async def _async_update_data(self) -> dict:
        forceer, self._forceer = self._forceer, False
        gelukt = False

        if forceer or "vehicle" not in self.d or self._verlopen("vehicle", 360):
            try:
                await self._vehicle()
                self._ok("vehicle")
            except Exception as err:  # noqa: BLE001
                self._fout("vehicle", err)
        if not self.vin:
            raise UpdateFailed("Voertuiginfo niet beschikbaar")

        # Snelle onderdelen, elke ronde
        oude_km = ((self.d.get("telemetry") or {}).get("odometer") or {}).get("value")
        for deel, ep in (("telemetry", "/v3/telemetry"), ("location", "/v1/location"),
                         ("health", "/v1/vehiclehealth/status")):
            try:
                self.d[deel] = (await self.api.get(ep, self.vin)).get("payload") or {}
                self._ok(deel)
                gelukt = True
            except Exception as err:  # noqa: BLE001
                self._fout(deel, err)
        nieuwe_km = ((self.d.get("telemetry") or {}).get("odometer") or {}).get("value")
        self._tank_import()
        if tank_detecteer(self.d["tank"], (self.d.get("telemetry") or {}).get("fuelLevel"), nieuwe_km,
                          self.views(), dt_util.utcnow(), self.optie("tank_liter")):
            self._stats_dirty = True
        self.d["rijdt"] = bool(oude_km is not None and nieuwe_km is not None and nieuwe_km > oude_km)
        if self.d["rijdt"] or (oude_km is None and nieuwe_km is not None):
            self.d["km_gewijzigd"] = dt_util.utcnow().isoformat()

        # Ritten: na beweging elke ronde (60 min lang), anders elk half uur
        gewijzigd = parse_ts(self.d.get("km_gewijzigd"))
        recent = gewijzigd is not None and dt_util.utcnow() - gewijzigd < timedelta(minutes=60)
        if forceer or recent or self._verlopen("trips", 30):
            try:
                nieuw = await self._trips()
                self._ok("trips")
                if tank_verfijn(self.d["tank"], self.views(), dt_util.utcnow()):
                    self._stats_dirty = True
                gelukt = True
                if nieuw or forceer or self._verlopen("summary", 60) or recent:
                    try:
                        await self._samenvatting()
                        self._ok("summary")
                    except Exception as err:  # noqa: BLE001
                        self._fout("summary", err)
            except Exception as err:  # noqa: BLE001
                self._fout("trips", err)

        if forceer or self._verlopen("notifications", 30):
            try:
                r = await self.api.get("/v2/notification/history", self.vin)
                items = []
                for p in r.get("payload") or []:
                    items += p.get("notifications") or []
                self.d["notifications"] = items
                self._ok("notifications")
            except Exception as err:  # noqa: BLE001
                self._fout("notifications", err)

        if forceer or self._verlopen("service", 360):
            try:
                r = await self.api.get("/v1/servicehistory/vehicle/summary", self.vin)
                self.d["service"] = (r.get("payload") or {}).get("serviceHistories") or []
                self._ok("service")
            except Exception as err:  # noqa: BLE001
                self._fout("service", err)

        if gelukt:
            self.d["laatst_gelukt"] = dt_util.utcnow().isoformat()
        elif not self.d.get("telemetry"):
            raise UpdateFailed("Toyota niet bereikbaar")
        self._save()
        if self._stats_dirty:
            self._stats_dirty = False
            self.import_statistics()
        return self.d

    # -- long-term statistics
    def import_statistics(self) -> None:
        if "recorder" not in self.hass.config.components:
            return
        from homeassistant.components.recorder.models import StatisticMeanType  # noqa: PLC0415
        from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
            async_add_external_statistics,
        )

        uren: dict[datetime, list[dict]] = defaultdict(list)
        for v in self.views():
            st = parse_ts(v["start"])
            if st is not None:
                uren[st.replace(minute=0, second=0, microsecond=0)].append(v)
        if not uren:
            return
        keys = sorted(uren)

        def meta(sid: str, naam: str, unit: str | None, uclass: str | None, mean: bool) -> dict:
            return {
                "source": DOMAIN,
                "statistic_id": f"{DOMAIN}:{sid}",
                "name": naam,
                "unit_of_measurement": unit,
                "unit_class": uclass,
                "has_sum": not mean,
                "mean_type": StatisticMeanType.ARITHMETIC if mean else StatisticMeanType.NONE,
            }

        for sid, naam, key in (
            ("ritscore", "Toyota ritscore", "score"),
            ("score_optrekken", "Toyota score optrekken", "optrekken"),
            ("score_remmen", "Toyota score remmen", "remmen"),
            ("score_constante_snelheid", "Toyota score constante snelheid", "constante_snelheid"),
            ("ev_aandeel", "Toyota % elektrisch (afstand)", "ev_pct_afstand"),
        ):
            rows = []
            for h in keys:
                m = [v for v in uren[h] if v[key] is not None]
                if not m:
                    continue
                w = sum(max(v["km"], 0.01) for v in m)
                rows.append({
                    "start": h,
                    "mean": round(sum(v[key] * max(v["km"], 0.01) for v in m) / w, 2),
                    "min": min(v[key] for v in m),
                    "max": max(v[key] for v in m),
                })
            if rows:
                unit = "%" if sid == "ev_aandeel" else None
                async_add_external_statistics(self.hass, meta(sid, naam, unit, None, True), rows)

        for sid, naam, unit, uclass, fn in (
            ("afstand", "Toyota afstand", "km", "distance", lambda v: v["km"]),
            ("afstand_elektrisch", "Toyota afstand elektrisch", "km", "distance", lambda v: v["ev_km"]),
            ("afstand_benzine", "Toyota afstand op benzine", "km", "distance", lambda v: v["benzine_km"]),
            ("brandstof", "Toyota brandstofverbruik", "L", "volume", lambda v: v["liter"]),
            ("rijtijd", "Toyota rijtijd", "min", "duration", lambda v: v["duur_s"] / 60),
            ("rijtijd_elektrisch", "Toyota rijtijd elektrisch", "min", "duration", lambda v: v["ev_s"] / 60),
            ("ritten", "Toyota aantal ritten", None, None, lambda v: 1),
        ):
            total, rows = 0.0, []
            for h in keys:
                total += sum(fn(v) for v in uren[h])
                rows.append({"start": h, "state": round(total, 3), "sum": round(total, 3)})
            async_add_external_statistics(self.hass, meta(sid, naam, unit, uclass, False), rows)

        # Tankbeurten op het uur van de beurt
        tank: dict[datetime, list[dict]] = defaultdict(list)
        for b in self.tankbeurten():
            t = parse_ts(b["tijdstip"])
            if t is not None:
                tank[dt_util.as_utc(t).replace(minute=0, second=0, microsecond=0)].append(b)
        if tank:
            for sid, naam, fn in (("getankt", "Toyota getankt", lambda b: b.get("liter") or 0),
                                  ("tankbeurten", "Toyota tankbeurten", lambda b: 1)):
                total, rows = 0.0, []
                for h in sorted(tank):
                    total += sum(fn(b) for b in tank[h])
                    rows.append({"start": h, "state": round(total, 2), "sum": round(total, 2)})
                async_add_external_statistics(
                    self.hass, meta(sid, naam, "L" if sid == "getankt" else None,
                                    "volume" if sid == "getankt" else None, False), rows)
            rows = [{"start": h, "mean": v, "min": v, "max": v}
                    for h in sorted(tank) for v in [next((b.get("verbruik") for b in tank[h]
                                                          if b.get("verbruik")), None)] if v]
            if rows:
                async_add_external_statistics(
                    self.hass, meta("verbruik_tankbeurt", "Toyota verbruik tussen tankbeurten",
                                    "L/100km", None, True), rows)


# --------------------------------------------------------------------------- setup


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Zolang de oude community-integratie er nog is: wachten, zodat de
    # entity_id's (sensor.toyota_*) vrij zijn als die verwijderd wordt.
    if hass.config_entries.async_entries("toyota"):
        raise ConfigEntryNotReady("Oude Toyota-integratie (toyota) is nog actief")
    coord = ToyotaCoordinator(hass, entry)
    await coord.async_load()
    if coord.vin and coord.d.get("telemetry"):
        # Opgeslagen gegevens: direct starten en op de achtergrond verversen, zodat een
        # trage of haperende Toyota-server het opstarten van HA niet ophoudt.
        coord.async_set_updated_data(coord.d)
        entry.async_create_background_task(hass, coord.async_refresh(), f"{DOMAIN} eerste ophalen")
    else:
        await coord.async_config_entry_first_refresh()
    entry.runtime_data = coord
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_opties_gewijzigd))

    if not hass.services.has_service(DOMAIN, "ophalen"):

        def _coords() -> list[ToyotaCoordinator]:
            return list(hass.data.get(DOMAIN, {}).values())

        async def _ophalen(call: ServiceCall) -> None:
            for c in _coords():
                await c.forceer()

        async def _route(call: ServiceCall) -> ServiceResponse:
            tid = str(call.data.get("trip_id"))
            for c in _coords():
                raw = c.d["trips"].get(tid)
                if raw is not None:
                    route = [{"lat": p.get("lat"), "lon": p.get("lon")} for p in raw.get("route") or []]
                    return {"trip_id": tid, "route": route, **card_trip(raw)}
            return {"trip_id": tid, "route": []}

        async def _ritten(call: ServiceCall) -> ServiceResponse:
            van = call.data.get("start")
            tot = call.data.get("end")
            van_dt = dt_util.as_utc(van) if isinstance(van, datetime) else parse_ts(van) if van else None
            tot_dt = dt_util.as_utc(tot) if isinstance(tot, datetime) else parse_ts(tot) if tot else None
            ritten: list[dict] = []
            for c in _coords():
                for raw in c.d["trips"].values():
                    begin = parse_ts((raw.get("summary") or {}).get("startTs"))
                    if begin is None or (van_dt and begin < van_dt) or (tot_dt and begin >= tot_dt):
                        continue
                    punten = [{"lat": p.get("lat"), "lon": p.get("lon")}
                              for p in raw.get("route") or []]
                    if not punten:  # geen route: tussenpunten uit de rijgedrag-meldingen
                        punten = [{"lat": b.get("lat"), "lon": b.get("lon")}
                                  for b in sorted(raw.get("behaviours") or [], key=lambda b: b.get("ts") or "")
                                  if b.get("lat") is not None and b.get("lon") is not None]
                    ritten.append({**card_trip(raw), "tussenpunten": punten, "_t": begin})
            ritten.sort(key=lambda r: r.pop("_t"))
            return {"trips": ritten}

        hass.services.async_register(DOMAIN, "ophalen", _ophalen)
        hass.services.async_register(DOMAIN, "get_trips", _ritten, supports_response=SupportsResponse.ONLY)
        hass.services.async_register(DOMAIN, "get_trip_route", _route, supports_response=SupportsResponse.ONLY)
    return True


async def _opties_gewijzigd(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        coord: ToyotaCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coord.store.async_save(coord.d)
        await coord.api.close()
    return ok
