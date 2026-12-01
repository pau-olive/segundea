"""GET /api/salud (sin token): latido de cada componente y su retraso.
Responde siempre 200 mientras la API viva (el healthcheck de Docker solo mira si la API responde);
el estado real va en `ok`."""
from fastapi import APIRouter

from ... import config
from ...db import conn
from ..comun import ok

router = APIRouter()

# Segundos sin latido a partir de los cuales un componente se da por atascado.
UMBRAL_SEG = {"radar": 900, "seguimiento": 1800, "motor": 900, "tareas": 300, "avisos": 600,
              "vigilante": 600, "negociador": 900, "api": 180,
              "externos": 26 * 3600}   # externos va una vez al día (04:30)
UMBRAL_DEFECTO = 900


@router.get("/api/salud")
def salud():
    try:
        with conn() as c:
            filas = c.execute("""select componente, ultimo_ok, ultimo_error, error,
                                        extract(epoch from now() - ultimo_ok) as retraso
                                 from salud order by componente""").fetchall()
    except Exception as e:  # sin base no hay nada que mirar, pero la API sí está viva
        return ok({"ok": False, "componentes": [], "actualizado_hace_seg": None,
                   "error": f"No se puede leer la base de datos: {type(e).__name__}"})
    componentes, todo_ok, retrasos = [], True, []
    for f in filas:
        retraso = None if f["retraso"] is None else int(f["retraso"])
        umbral = UMBRAL_SEG.get(f["componente"], UMBRAL_DEFECTO)
        error_vigente = f["ultimo_error"] is not None and (f["ultimo_ok"] is None or f["ultimo_error"] > f["ultimo_ok"])
        bien = retraso is not None and retraso <= umbral and not error_vigente
        todo_ok &= bien
        if retraso is not None and f["componente"] != "api":
            retrasos.append(retraso)
        componentes.append({"componente": f["componente"], "ultimo_ok": f["ultimo_ok"],
                            "ultimo_error": f["ultimo_error"], "error": f["error"], "error_vigente": error_vigente,
                            "retraso_seg": retraso, "umbral_seg": umbral, "ok": bien})
    # «actualizado hace»: el latido más reciente de cualquier componente que no sea la propia API
    return ok({"ok": bool(filas) and todo_ok, "componentes": componentes,
               "actualizado_hace_seg": min(retrasos) if retrasos else None, "demo": config.DEMO})
