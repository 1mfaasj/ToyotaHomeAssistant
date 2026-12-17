"""Headers die de Toyota-gateway sinds 16-12-2026 eist."""

from unittest.mock import PropertyMock, patch

from pytoyoda.utils.helpers import generate_hmac_sha256

from custom_components.toyotahomeassistant.api import (
    APP_VERSIE,
    OS_NAAM,
    ToyotaVerbinding,
    _Controller,
)


def test_headers_bevatten_osname_en_actuele_appversie():
    ctl = ToyotaVerbinding("a@b.nl", "geheim")._ctl
    # _uuid komt normaal uit het token na het inloggen
    with patch.object(_Controller, "_uuid", new_callable=PropertyMock, return_value="test-uuid"):
        h = ctl._prepare_headers(vin="VIN123")
    assert h["x-osname"] == OS_NAAM
    assert h["x-appversion"] == APP_VERSIE
    assert h["x-client-ref"] == generate_hmac_sha256(APP_VERSIE, "test-uuid")
    assert h["vin"] == "VIN123"
