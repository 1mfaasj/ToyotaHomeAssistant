"""Berekeningen: rit-weergave, totalen, Toyota-periodes."""

from __future__ import annotations

from custom_components.toyotahomeassistant import aggregate, card_trip, trip_view

from .conftest import make_trip


def test_trip_view_eenheden_en_coaching() -> None:
    v = trip_view(make_trip("x", "2026-11-29T08:00:00Z", "2026-11-29T08:10:00Z", 10.0, 90, 4.0,
                            ml=450.0, behaviours=[{"type": "A", "good": True}, {"type": "B", "good": False},
                                                  {"type": "C", "good": True}, {"type": "Z", "good": True}]))
    assert v["km"] == 10.0 and v["ev_km"] == 4.0 and v["benzine_km"] == 6.0
    assert v["liter"] == 0.45 and v["l_100km"] == 4.5
    assert v["ev_pct_afstand"] == 40.0 and v["ev_pct_tijd"] == 40.0
    assert v["coaching_goed"] == {"optrekken": 1, "remmen": 0, "constant": 1}
    assert v["coaching_slecht"] == {"optrekken": 0, "remmen": 1, "constant": 0}


def test_ev_niet_meer_dan_afstand() -> None:
    v = trip_view(make_trip("x", "2026-11-29T08:00:00Z", None, 0.1, 100, 0.2))
    assert v["ev_km"] == 0.1 and v["benzine_km"] == 0.0 and v["l_100km"] is None


def test_aggregate_km_gewogen() -> None:
    a = aggregate([
        trip_view(make_trip("a", "2026-11-29T08:00:00Z", None, 10.0, 90, 4.0)),
        trip_view(make_trip("b", "2026-11-29T09:00:00Z", None, 30.0, 70, 6.0)),
    ])
    assert a["ritten"] == 2 and a["km"] == 40.0
    assert a["score"] == 75.0  # (90*10 + 70*30) / 40
    assert a["ev_pct_afstand"] == 25.0
    assert a["beste_rit"] == 90 and a["slechtste_rit"] == 70
    assert a["beste_rit_info"] == {"start": "2026-11-29T08:00:00Z", "km": 10.0, "score": 90}
    assert a["slechtste_rit_info"]["km"] == 30.0


def test_aggregate_leeg() -> None:
    a = aggregate([])
    assert a["ritten"] == 0 and a["score"] is None and a["l_100km"] is None
    assert a["beste_rit_info"] is None


def test_card_trip_vorm_oude_integratie() -> None:
    c = card_trip(make_trip("a", "2026-11-29T08:00:00Z", "2026-11-29T08:10:00Z", 10.0, 90, 4.0))
    assert c["start_ts"] == "2026-11-29T08:00:00Z" and c["start"] == {"lat": 52.0, "lon": 5.0}
    assert c["stats"]["distance_m"] == 10000 and c["scores"]["global"] == 90
    assert c["route_point_count"] == 0


def test_apparaatnaam() -> None:
    from custom_components.toyotahomeassistant.entity import apparaatnaam

    assert apparaatnaam({"vin": "X1", "nickName": "X1", "carlineName": "Corolla HB/TS"}) == "Corolla"
    assert apparaatnaam({"vin": "X1", "nickName": "Zwarte", "carlineName": "Corolla HB/TS"}) == "Zwarte"
    assert apparaatnaam({}) == "Toyota"
