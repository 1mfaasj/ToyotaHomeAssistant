"""Afgeleide gegevens: onderhoud, hybride-accugarantie en tankbeurten.

Pure functies (geen HA-objecten), zodat ze los te testen zijn.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

SOORT = {"HSC": "onderhoud", "VDE": "aflevering"}

# Hybride-accu (Toyota Relax / Hybrid Battery Extended Care, Europa):
# basis 5 jaar / 100.000 km; elke Hybrid Service Check (HSC) bij Toyota
# verlengt 1 jaar / 15.000 km, tot max 15 jaar na de eerste registratie.
ACCU_BASIS_JAAR, ACCU_BASIS_KM = 5, 100_000
ACCU_STAP_KM, ACCU_MAX_JAAR = 15_000, 15


def _plus_jaren(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 februari
        return d.replace(year=d.year + n, day=28)


def _plus_maanden(d: date, n: int) -> date:
    m = d.month - 1 + n
    j, m = d.year + m // 12, m % 12 + 1
    for dag in (d.day, 30, 29, 28):
        try:
            return d.replace(year=j, month=m, day=dag)
        except ValueError:
            continue
    return d


def _datum(s: Any) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def beurten(service: list[dict]) -> list[dict]:
    """Ruwe servicehistorie -> oplopend op datum, met interval t.o.v. de vorige."""
    out: list[dict] = []
    for s in service or []:
        d = _datum(s.get("serviceDate"))
        if d is None:
            continue
        try:
            km = int(float(s.get("mileage"))) if s.get("mileage") not in (None, "") else None
        except (TypeError, ValueError):
            km = None
        out.append({"datum": d.isoformat(), "km": km, "categorie": s.get("serviceCategory"),
                    "soort": SOORT.get(s.get("serviceCategory"), s.get("serviceCategory") or "beurt"),
                    "garage": s.get("serviceProvider") or "dealer"})
    out.sort(key=lambda b: b["datum"])
    for vorige, b in zip(out, out[1:], strict=False):
        dagen = (date.fromisoformat(b["datum"]) - date.fromisoformat(vorige["datum"])).days
        b["dagen_sinds_vorige"] = dagen
        if b["km"] is not None and vorige["km"] is not None:
            b["km_sinds_vorige"] = b["km"] - vorige["km"]
            b["km_per_jaar"] = round(b["km_sinds_vorige"] / dagen * 365.25) if dagen > 30 else None
    return out


def _km_per_dag(lijst: list[dict], km_nu: float | None, vandaag: date) -> float | None:
    """Rijtempo sinds de laatste beurt; bij te weinig data het gemiddelde over de hele historie."""
    met = [b for b in lijst if b["km"] is not None]
    if not met or km_nu is None:
        return None
    laatste = met[-1]
    dagen = (vandaag - date.fromisoformat(laatste["datum"])).days
    if dagen >= 30 and km_nu > laatste["km"]:
        return (km_nu - laatste["km"]) / dagen
    eerste = met[0]
    dagen = (vandaag - date.fromisoformat(eerste["datum"])).days
    return (km_nu - eerste["km"]) / dagen if dagen > 30 and km_nu > eerste["km"] else None


def onderhoud(service: list[dict], km_nu: float | None, vandaag: date,
              maanden: int = 12, km_interval: int = 15_000) -> dict | None:
    """Volgende beurt: laatste + `maanden`, of eerder als `km_interval` (bij het huidige tempo) eerder komt."""
    lijst = beurten(service)
    if not lijst:
        return None
    laatste = lijst[-1]
    d = date.fromisoformat(laatste["datum"])
    volgende, reden = _plus_maanden(d, maanden), "tijd"
    sinds = int(km_nu - laatste["km"]) if km_nu is not None and laatste["km"] is not None else None
    tempo = _km_per_dag(lijst, km_nu, vandaag)
    km_te_gaan = km_interval - sinds if sinds is not None else None
    if km_te_gaan is not None and tempo:
        op_km = vandaag + timedelta(days=int(km_te_gaan / tempo))
        if op_km < volgende:
            volgende, reden = op_km, "km"
    eerste = next((b for b in lijst if b["km"] is not None), None)
    jaren = (vandaag - date.fromisoformat(eerste["datum"])).days / 365.25 if eerste else 0
    return {
        "volgende": volgende,
        "reden": reden,
        "dagen_te_gaan": (volgende - vandaag).days,
        "km_te_gaan": km_te_gaan,
        "te_laat": (volgende - vandaag).days < 0 or (km_te_gaan is not None and km_te_gaan < 0),
        "laatste": laatste,
        "km_sinds_laatste": sinds,
        "km_per_jaar": round(tempo * 365.25) if tempo else None,
        "km_per_jaar_totaal": round((km_nu - eerste["km"]) / jaren) if eerste and km_nu and jaren > 0.5 else None,
        "beurten": lijst,
        "interval": {"maanden": maanden, "km": km_interval},
    }


def accugarantie(service: list[dict], km_nu: float | None, vandaag: date,
                 eerste_gebruik: str | None = None) -> dict | None:
    """Indicatie geldigheid garantie hybride-accu (zie constanten bovenaan)."""
    lijst = beurten(service)
    start = _datum(eerste_gebruik)
    if start is None:
        lev = next((b for b in lijst if b["categorie"] == "VDE"), None) or (lijst[0] if lijst else None)
        start = _datum(lev["datum"]) if lev else None
    if start is None:
        return None
    max_datum = _plus_jaren(start, ACCU_MAX_JAAR)
    tot, km_grens, bron = _plus_jaren(start, ACCU_BASIS_JAAR), ACCU_BASIS_KM, "basisgarantie"
    hsc = [b for b in lijst if b["categorie"] == "HSC"]
    if hsc:
        h = hsc[-1]
        h_tot = _plus_jaren(date.fromisoformat(h["datum"]), 1)
        h_km = (h["km"] or 0) + ACCU_STAP_KM
        # Binnen de basisgarantie telt die; daarna de laatste check
        if h_tot > tot or (km_nu or 0) > km_grens:
            tot, km_grens, bron = h_tot, h_km, f"Hybrid Service Check {h['datum']}"
    tot = min(tot, max_datum)
    km_te_gaan = int(km_grens - km_nu) if km_nu is not None else None
    tempo = _km_per_dag(lijst, km_nu, vandaag)
    effectief, reden = tot, "tijd"
    if km_te_gaan is not None and tempo:
        op_km = vandaag + timedelta(days=int(km_te_gaan / tempo))
        if op_km < effectief:
            effectief, reden = op_km, "km"
    return {
        "geldig_tot": tot,
        "km_grens": km_grens,
        "km_te_gaan": km_te_gaan,
        "verwacht_einde": effectief,
        "reden": reden,
        "dagen_te_gaan": (effectief - vandaag).days,
        "geldig": tot >= vandaag and (km_te_gaan is None or km_te_gaan >= 0),
        "bron": bron,
        "eerste_registratie": start.isoformat(),
        "uiterlijk": max_datum.isoformat(),
        "laatste_mogelijk": max_datum <= vandaag,
        "toelichting": ("Indicatie volgens Toyota Relax: elke Hybrid Service Check bij Toyota verlengt "
                        "de accugarantie met 1 jaar / 15.000 km (wat het eerst komt), tot 15 jaar na registratie."),
    }


# --------------------------------------------------------------------------- tanken


def tank_detecteer(tank: dict, pct: float | None, km: float | None, views: list[dict],
                   nu: datetime, tank_liter: float) -> bool:
    """Brandstofpeil verwerken; True als er een (nieuwe of bijgewerkte) tankbeurt is.

    Sprong >= 10 %-punt = getankt. Tijdstip/plek = start van de laatste rit die
    begon na de vorige peilwijziging (= wegrijden bij de pomp); later binnenkomende
    ritten verfijnen dat nog (tank_verfijn). Tweede sprong binnen 3 uur = zelfde beurt.
    """
    if pct is None:
        return False
    oud, oud_ts = tank.get("pct"), tank.get("pct_ts")
    gewijzigd = False
    if oud is not None and pct - oud >= 10:
        lijst = tank.setdefault("beurten", [])
        vorige = lijst[-1] if lijst else None
        gezien = dt_util.parse_datetime(vorige["gezien"]) if vorige and vorige.get("gezien") else None
        if vorige and gezien and nu - gezien < timedelta(hours=3):
            vorige["naar_pct"] = round(pct)
            vorige["liter"] = round((pct - vorige["van_pct"]) / 100 * tank_liter, 1)
            vorige["gezien"] = nu.isoformat()
        else:
            lijst.append({
                "tijdstip": nu.isoformat(), "van_pct": round(oud), "naar_pct": round(pct),
                "liter": round((pct - oud) / 100 * tank_liter, 1),
                "km_stand": round(km) if km is not None else None,
                "lat": None, "lon": None, "bron": "melding",
                "zoek_vanaf": oud_ts, "gezien": nu.isoformat(),
            })
            tank_verfijn(tank, views, nu)
        gewijzigd = True
    if pct != oud:
        tank["pct"], tank["pct_ts"] = pct, nu.isoformat()
    return gewijzigd


def tank_verfijn(tank: dict, views: list[dict], nu: datetime) -> bool:
    """Recente beurten zonder rit: tijdstip/plek = start van de rit vanaf de pomp."""
    gewijzigd = False
    for b in tank.get("beurten") or []:
        if b.get("bron") == "rit" or not b.get("gezien"):
            continue
        gezien = dt_util.parse_datetime(b["gezien"])
        if gezien is None or nu - gezien > timedelta(hours=12):
            continue
        van = dt_util.parse_datetime(b["zoek_vanaf"]) if b.get("zoek_vanaf") else gezien - timedelta(days=3)
        kandidaten = [v for v in views if (s := dt_util.parse_datetime(v["start"] or "")) and van < s <= gezien]
        if kandidaten:
            r = max(kandidaten, key=lambda v: v["start"])
            b["tijdstip"] = dt_util.parse_datetime(r["start"]).isoformat()
            b["lat"], b["lon"] = r["van"]
            b["bron"] = "rit"
            gewijzigd = True
    return gewijzigd


def tank_import(tank: dict, attrs: dict) -> int:
    """Historie van de oude template-sensor (nieuwste eerst) overnemen."""
    oud = [h for h in attrs.get("historie") or [] if isinstance(h, dict) and h.get("tijdstip")]
    bestaand = {b["tijdstip"][:16] for b in tank.get("beurten") or []}
    nieuw = []
    for h in reversed(oud):
        t = dt_util.parse_datetime(str(h["tijdstip"]))
        if t is None or t.isoformat()[:16] in bestaand:
            continue
        nieuw.append({"tijdstip": t.isoformat(), "van_pct": h.get("van_pct"), "naar_pct": h.get("naar_pct"),
                      "liter": h.get("liter"), "km_stand": h.get("km_stand"), "lat": h.get("lat"),
                      "lon": h.get("lon"), "bron": h.get("bron") or "melding", "gezien": h.get("gezien")})
    tank["beurten"] = sorted((tank.get("beurten") or []) + nieuw, key=lambda b: b["tijdstip"])
    if tank.get("pct") is None and attrs.get("laatste_pct") is not None:
        try:
            tank["pct"] = float(attrs["laatste_pct"])
        except (TypeError, ValueError):
            pass
    return len(nieuw)


def tank_overzicht(tank: dict, views: list[dict], tank_liter: float) -> list[dict]:
    """Alle beurten (oud -> nieuw) met km en verbruik sinds de vorige.

    verbruik = gedaald peil (vorige 'naar' -> deze 'van') x tankinhoud / km;
    verbruik_ritten = wat de auto zelf per rit mat over dezelfde periode.
    """
    out: list[dict] = []
    for b in tank.get("beurten") or []:
        r = {k: v for k, v in b.items() if k not in ("zoek_vanaf",)}
        t = dt_util.as_local(dt_util.parse_datetime(b["tijdstip"]))
        r["datum"], r["tijd"] = t.strftime("%Y-%m-%d"), t.strftime("%H:%M")
        vorige = out[-1] if out else None
        if vorige and r.get("km_stand") is not None and vorige.get("km_stand") is not None:
            km = r["km_stand"] - vorige["km_stand"]
            r["km_sinds_vorige"] = km
            r["dagen_sinds_vorige"] = (t.date() - date.fromisoformat(vorige["datum"])).days
            if km >= 50 and vorige.get("naar_pct") is not None and r.get("van_pct") is not None:
                liter = (vorige["naar_pct"] - r["van_pct"]) / 100 * tank_liter
                r["verbruik"] = round(liter / km * 100, 2) if liter > 0 else None
            ritten = [v for v in views if _utc(vorige["tijdstip"]) <= _utc(v["start"]) < _utc(b["tijdstip"])]
            rkm = sum(v["km"] for v in ritten)
            if rkm >= 0.8 * km >= 40:
                r["verbruik_ritten"] = round(sum(v["liter"] for v in ritten) / rkm * 100, 2)
                r["ev_pct"] = round(sum(v["ev_km"] for v in ritten) / rkm * 100, 1)
        else:
            r["km_sinds_vorige"] = None
        out.append(r)
    return out


def _utc(s: str | None) -> str:
    d = dt_util.parse_datetime(s or "")
    return dt_util.as_utc(d).isoformat() if d else ""
