"""Pruebas de rutas/app_updates.py (actualizaciones de la app): van sin token y solo sirven ficheros publicados.

    DATABASE_URL=.../segundea_app_test PYTHONPATH=. pytest tests/test_app_updates.py
"""
import json
import sys

import pytest
from fastapi.testclient import TestClient

from segundea import config


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "API_TOKEN", "token-de-prueba")
    monkeypatch.setitem(sys.modules, "segundea.asistente", None)
    monkeypatch.setenv("SEGUNDEA_WEB_DIST", str(tmp_path / "no-hay-web"))
    from segundea.api.rutas import app_updates
    ota, apk = tmp_path / "ota", tmp_path / "apk"
    ota.mkdir(); apk.mkdir()
    monkeypatch.setattr(app_updates, "DIR_OTA", ota)
    monkeypatch.setattr(app_updates, "DIR_APK", apk)
    from segundea.api.app import crear_app
    with TestClient(crear_app(latido_seg=60)) as c:
        yield c, ota, apk


def _publicar(ota, runtime="1.0.1", id_dir="20261108-230000-abcd"):
    d = ota / runtime / id_dir
    (d / "_expo/static/js/android").mkdir(parents=True)
    (d / "_expo/static/js/android/index-x.hbc").write_bytes(b"BUNDLE")
    (d / "assets").mkdir()
    (d / "assets/abc123").write_bytes(b"\x89PNG")
    man = {"id": "11111111-2222-5333-8444-555555555555", "runtimeVersion": runtime, "launchAsset": {}, "assets": []}
    (d / "manifest-testserver.json").write_text(json.dumps(man))
    (d / "firma-testserver.txt").write_text("FIRMA==")
    (d / "info.json").write_text("{}")
    (ota / runtime / "ultima").symlink_to(id_dir)
    return d


def test_manifiesto_multipart_firmado_y_sin_token(entorno):
    c, ota, _ = entorno
    _publicar(ota)
    r = c.get("/api/app/updates/manifest", headers={
        "expo-runtime-version": "1.0.1", "expo-platform": "android", "expo-protocol-version": "1",
        "expo-expect-signature": "sig, keyid, alg", "accept": "multipart/mixed,application/expo+json,application/json"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("multipart/mixed; boundary=")
    assert r.headers["expo-protocol-version"] == "1"
    cuerpo = r.text
    assert 'name="manifest"' in cuerpo and 'expo-signature: sig="FIRMA==", keyid="main"' in cuerpo
    assert '"runtimeVersion": "1.0.1"' in cuerpo
    assert 'name="extensions"' in cuerpo


def test_sin_actualizacion_para_esa_runtime(entorno):
    c, ota, _ = entorno
    _publicar(ota)
    r = c.get("/api/app/updates/manifest", headers={"expo-runtime-version": "9.9.9", "expo-platform": "android"})
    assert r.status_code == 204


def test_assets_y_rutas_peligrosas(entorno):
    c, ota, _ = entorno
    _publicar(ota)
    r = c.get("/api/app/updates/assets/1.0.1/20261108-230000-abcd/_expo/static/js/android/index-x.hbc")
    assert r.status_code == 200 and r.content == b"BUNDLE"
    assert r.headers["content-type"].startswith("application/javascript")
    assert c.get("/api/app/updates/assets/1.0.1/20261108-230000-abcd/manifest-testserver.json").status_code == 404
    assert c.get("/api/app/updates/assets/1.0.1/20261108-230000-abcd/../../../etc/passwd").status_code == 404
    assert c.get("/api/app/updates/assets/..%2F..%2F/x/y").status_code == 404


def test_version_y_apk(entorno):
    c, _, apk = entorno
    assert c.get("/api/app/version").status_code == 404
    (apk / "segundea-1.0.2.apk").write_bytes(b"PK")
    (apk / "version.json").write_text(json.dumps({"version": "1.0.2", "versionCode": 3, "apk": "segundea-1.0.2.apk"}))
    v = c.get("/api/app/version").json()
    assert v["versionCode"] == 3
    r = c.get("/api/app/apk/segundea-1.0.2.apk")
    assert r.status_code == 200 and r.content == b"PK"
    assert c.get("/api/app/apk/version.json").status_code == 404


def test_lo_demas_sigue_pidiendo_token(entorno):
    c, _, _ = entorno
    assert c.get("/api/resumen").status_code == 401
    assert c.get("/api/appx").status_code == 401
