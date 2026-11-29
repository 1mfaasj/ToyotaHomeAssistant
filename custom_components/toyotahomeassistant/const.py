"""Constanten Toyota (eigen)."""

DOMAIN = "toyotahomeassistant"
PREFIX = "toyota"  # entity_id's: sensor.toyota_<sleutel>
SCAN_MINUTEN = 5
TRIPS_ENDPOINT = (
    "/v1/trips?from={f}&to={t}&route=false&summary={s}&limit={l}&offset={o}"
)
RECENT_TRIPS = 20
LOOKBACK_DAGEN = 90
