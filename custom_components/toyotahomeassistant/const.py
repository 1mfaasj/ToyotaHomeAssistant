"""Constanten Toyota (eigen)."""

DOMAIN = "toyotahomeassistant"
PREFIX = "toyota"  # entity_id's: sensor.toyota_<sleutel>
SCAN_MINUTEN = 5
TRIPS_ENDPOINT = (
    "/v1/trips?from={f}&to={t}&route=false&summary={s}&limit={l}&offset={o}"
)
RECENT_TRIPS = 20
LOOKBACK_DAGEN = 90

# Instelbaar via Opties
OPTIE_STANDAARD = {
    "tank_liter": 43,  # Corolla 1.8/2.0 hybride
    "service_maanden": 12,
    "service_km": 15000,
}
