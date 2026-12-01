"""Actualizaciones de la app Android desde el propio servidor (sin servicios de terceros).

Va SIN token (expo-updates no lo manda) y solo sirve ficheros ya publicados; no firma ni calcula nada:
- GET /api/app/updates/manifest        → protocolo Expo Updates v1: el último manifiesto publicado para la
                                          runtime pedida (cabecera expo-runtime-version), firmado por
                                          app/scripts/publicar.sh, en multipart/mixed (o JSON si lo pide así).
- GET /api/app/updates/assets/{runtime}/{id}/{ruta}  → bundle y assets de esa actualización.
- GET /api/app/version                 → <datos>/apk/version.json (última APK, de compilar-apk.sh).
- GET /api/app/apk/{nombre}            → la APK.
Carpetas: SEGUNDEA_DIR_OTA (<datos>/app-updates) y SEGUNDEA_DIR_APK (<datos>/apk); <datos> = SEGUNDEA_DATOS.
"""
import json
import mimetypes
import os
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response

from ... import config
from ..comun import ErrorApi, ok

router = APIRouter()

DIR_OTA = Path(os.environ.get("SEGUNDEA_DIR_OTA", os.path.join(config.DATOS_DIR, "app-updates")))
DIR_APK = Path(os.environ.get("SEGUNDEA_DIR_APK", os.path.join(config.DATOS_DIR, "apk")))
SEGURO = re.compile(r"^[A-Za-z0-9._\-]+$")
APK = re.compile(r"^segundea-[A-Za-z0-9._\-]+\.apk$")
SIN_CACHE = {"cache-control": "private, max-age=0", "expo-protocol-version": "1", "expo-sfv-version": "0"}


def _dentro(base: Path, *partes: str) -> Path:
    """Ruta dentro de `base` (sin escapar con .. ni enlaces hacia fuera)."""
    p = base.joinpath(*partes).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ErrorApi(404, "No encontrado")
    return p


def _host(request: Request) -> str:
    """host_puerto como lo nombra publicar.sh (manifest-<host>.json)."""
    h = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    return h.split(",")[0].strip().replace(":", "_").lower()


def _ultima(runtime: str) -> Path | None:
    d = _dentro(DIR_OTA, runtime)
    if not d.is_dir():
        return None
    ult = d / "ultima"
    if ult.exists():
        return ult.resolve()
    cand = sorted((x for x in d.iterdir() if x.is_dir() and (x / "info.json").exists()), key=lambda x: x.name)
    return cand[-1] if cand else None


@router.get("/api/app/updates/manifest")
def manifiesto(request: Request):
    runtime = request.headers.get("expo-runtime-version") or request.query_params.get("runtime-version") or ""
    plataforma = request.headers.get("expo-platform") or request.query_params.get("platform") or "android"
    if plataforma != "android":
        raise ErrorApi(400, "Solo hay actualizaciones para Android")
    if not runtime or not SEGURO.match(runtime):
        raise ErrorApi(400, "Falta la cabecera expo-runtime-version")
    d = _ultima(runtime)
    if d is None:
        # Sin actualizaciones publicadas para esta versión: la app sigue con lo que tiene
        return Response(status_code=204, headers=SIN_CACHE)
    host = _host(request)
    m = d / f"manifest-{host}.json"
    if not m.exists():
        variantes = sorted(d.glob("manifest-*.json"))
        if not variantes:
            raise ErrorApi(404, "La actualización publicada no tiene manifiesto")
        m = variantes[0]
    cuerpo = m.read_bytes()
    firma_f = d / m.name.replace("manifest-", "firma-").replace(".json", ".txt")
    cab_firma = {}
    if request.headers.get("expo-expect-signature") and firma_f.exists():
        cab_firma = {"expo-signature": f'sig="{firma_f.read_text().strip()}", keyid="main"'}

    acepta = request.headers.get("accept", "")
    if "multipart/mixed" not in acepta and acepta:
        return Response(cuerpo, media_type="application/expo+json", headers={**SIN_CACHE, **cab_firma})

    limite = f"segundea-{uuid.uuid4().hex}"
    partes = [
        f"--{limite}\r\n".encode(),
        b'Content-Type: application/json; charset=utf-8\r\nContent-Disposition: form-data; name="manifest"\r\n',
        *(f"{k}: {v}\r\n".encode() for k, v in cab_firma.items()),
        b"\r\n", cuerpo, b"\r\n",
        f"--{limite}\r\n".encode(),
        b'Content-Type: application/json\r\nContent-Disposition: form-data; name="extensions"\r\n\r\n',
        json.dumps({"assetRequestHeaders": {}}).encode(), b"\r\n",
        f"--{limite}--\r\n".encode(),
    ]
    return Response(b"".join(partes), media_type=f"multipart/mixed; boundary={limite}", headers=SIN_CACHE)


@router.get("/api/app/updates/assets/{runtime}/{id_dir}/{ruta:path}")
def asset(runtime: str, id_dir: str, ruta: str):
    if not SEGURO.match(runtime) or not SEGURO.match(id_dir):
        raise ErrorApi(404, "No encontrado")
    p = _dentro(DIR_OTA, runtime, id_dir, ruta)
    if not p.is_file() or p.name.startswith(("manifest-", "firma-")):
        raise ErrorApi(404, "No encontrado")
    tipo = "application/javascript" if p.suffix in (".hbc", ".js", ".bundle") else (mimetypes.guess_type(p.name)[0] or "application/octet-stream")
    return FileResponse(p, media_type=tipo, headers={"cache-control": "public, max-age=31536000, immutable"})


@router.get("/api/app/version")
def version():
    f = DIR_APK / "version.json"
    if not f.exists():
        raise ErrorApi(404, "No hay ninguna APK publicada")
    return ok(json.loads(f.read_text(encoding="utf-8")))


@router.get("/api/app/apk/{nombre}")
def apk(nombre: str):
    if not APK.match(nombre):
        raise ErrorApi(404, "No encontrado")
    p = _dentro(DIR_APK, nombre)
    if not p.is_file():
        raise ErrorApi(404, "No encontrado")
    return FileResponse(p, media_type="application/vnd.android.package-archive", filename=nombre)
