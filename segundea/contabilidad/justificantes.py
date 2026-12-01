"""Justificantes (facturas, tickets) en disco: <raíz>/AAAA/MM/<prefijo>-<nombre>.<ext>.
Raíz: SEGUNDEA_JUSTIFICANTES (por defecto <SEGUNDEA_DATOS>/justificantes). En la base se guarda la ruta
RELATIVA a la raíz; nunca se sirve nada fuera de ella."""
import base64
import binascii
import datetime as dt
import os
import re
import secrets
import unicodedata
from pathlib import Path

from .. import config

DEFECTO = os.path.join(config.DATOS_DIR, "justificantes")
MAX_BYTES = 10 * 1024 * 1024
TIPOS = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
         ".webp": "image/webp", ".heic": "image/heic", ".gif": "image/gif"}
# primeros bytes de cada formato (para no guardar cualquier cosa con una extensión cambiada)
FIRMAS = {".pdf": [b"%PDF"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".png": [b"\x89PNG"],
          ".gif": [b"GIF8"], ".webp": [b"RIFF"], ".heic": [b"ftyp"]}


class JustificanteNoValido(ValueError):
    pass


def raiz() -> Path:
    return Path(os.environ.get("SEGUNDEA_JUSTIFICANTES") or DEFECTO).resolve()


def _limpio(nombre: str) -> str:
    n = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    n = re.sub(r"[^A-Za-z0-9._-]+", "-", n).strip("-.")
    return n[:80] or "justificante"


def guardar(contenido_base64: str, nombre_fichero: str, fecha: dt.date | None = None, prefijo: str = "") -> str:
    """Decodifica, valida tipo y tamaño, y guarda. Devuelve la ruta relativa 'AAAA/MM/fichero'."""
    ext = Path(nombre_fichero or "").suffix.lower()
    if ext not in TIPOS:
        raise JustificanteNoValido(f"tipo de fichero no admitido ({ext or 'sin extensión'}); "
                                   f"vale: {', '.join(sorted(TIPOS))}")
    datos_b64 = contenido_base64.split(",", 1)[1] if contenido_base64.startswith("data:") else contenido_base64
    try:
        datos = base64.b64decode(datos_b64, validate=True)
    except (binascii.Error, ValueError):
        raise JustificanteNoValido("el justificante no es base64 válido")
    if not datos:
        raise JustificanteNoValido("el justificante está vacío")
    if len(datos) > MAX_BYTES:
        raise JustificanteNoValido(f"el justificante pasa de {MAX_BYTES // (1024 * 1024)} MB")
    firmas = FIRMAS.get(ext, [])
    if firmas and not any(datos[:12].startswith(f) or f in datos[:12] for f in firmas):
        raise JustificanteNoValido(f"el contenido no parece un {ext[1:].upper()}")
    f = fecha or dt.date.today()
    rel = Path(f"{f.year:04d}") / f"{f.month:02d}" / \
        f"{prefijo + '-' if prefijo else ''}{secrets.token_hex(4)}-{_limpio(Path(nombre_fichero).stem)}{ext}"
    destino = raiz() / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.write_bytes(datos)
    tmp.replace(destino)
    return rel.as_posix()


def ruta_segura(rel: str) -> Path | None:
    """Ruta absoluta de un justificante si existe y está dentro de la raíz; si no, None."""
    if not rel:
        return None
    base = raiz()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        return None
    return p


def tipo(p: Path) -> str:
    return TIPOS.get(p.suffix.lower(), "application/octet-stream")


def borrar(rel: str | None) -> None:
    p = ruta_segura(rel) if rel else None
    if p:
        p.unlink(missing_ok=True)
