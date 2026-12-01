"""Vigilante: que nada falle en silencio.

Cada vuelta mira:
  · latidos viejos en `salud` (umbral por componente, se puede cambiar con ajustes.vigilante_umbrales_min)
  · `limitador` pausado (freno por 403/429/captcha)
  · cero anuncios nuevos en 30 min entre las 8 y las 24 h (hora de España)
  · picos de errores (fallo() seguidos de un componente, tareas en error) y de 404 (desaparecidos en 1 h)
  · datos raros: precios absurdos o saltos bruscos en `precios`, caída brusca de anuncios activos
Un aviso al abrirse cada incidente y otro cuando se recupera (tras 2 vueltas seguidas limpio), sin repetir.
Solo se vigilan los componentes que ya han latido alguna vez (si uno no está desplegado, no hay fila).

Latido EXTERNO (si se cae el servidor entero, nadie de dentro puede avisar):
  1. Crear un check en https://healthchecks.io (gratis): periodo 5 min, gracia 5 min, e integrar
     ahí Telegram/correo para que avise él.
  2. Poner su URL de ping en HEALTHCHECK_URL (p.ej. https://hc-ping.com/<uuid>) en el .env.
  3. Este proceso hace ping cada minuto mientras está vivo; si hay incidentes abiertos manda
     el ping a <url>/fail con el resumen, para que también salte desde fuera.
"""
import logging
from datetime import timedelta, timezone

import httpx

from ..db import conn, ajuste
from ..salud import aviso_sistema
from .comun import env, ahora_madrid, leer_estado, poner_estado

log = logging.getLogger("segundea.avisos")

UMBRALES_MIN = {"radar": 15, "seguimiento": 120, "motor": 30, "tareas": 10, "api": 5}
NOMBRES = {"radar": "Radar", "seguimiento": "Seguimiento", "motor": "Motor", "tareas": "Cola de tareas",
           "api": "API/web", "negociador": "Negociador"}
VUELTAS_PARA_CERRAR = 2
ERRORES_PICO = 5             # fallos distintos de un componente en 15 min
TAREAS_ERROR_PICO = 5        # tareas en error en 1 h
DESAPARECIDOS_MIN = 40       # 404 en 1 h a partir de los que se mira si es pico
CAIDA_ACTIVOS_PCT = 0.30     # caída de anuncios activos en ~1 h
CAIDA_ACTIVOS_MIN = 100
PRECIO_ABSURDO = (2, 20000)  # € de mediana fuera de esto = dato raro
SALTO_PRECIO = 0.6           # mediana que cambia > 60 % de un día a otro con ≥ 5 comparables


def _iso(dt) -> str:
    """ISO en UTC: así las marcas guardadas se comparan bien como texto."""
    return dt.astimezone(timezone.utc).isoformat()


def _latidos(c, ahora) -> dict:
    umbrales = {**UMBRALES_MIN, **(ajuste("vigilante_umbrales_min", {}) or {})}
    problemas = {}
    for s in c.execute("select * from salud").fetchall():
        comp = s["componente"]
        lim = umbrales.get(comp)
        if lim is None:
            continue
        if s["ultimo_ok"] is None or ahora - s["ultimo_ok"] > timedelta(minutes=lim):
            hace = "nunca" if s["ultimo_ok"] is None else \
                f"hace {int((ahora - s['ultimo_ok']).total_seconds() // 60)} min"
            err = f"\nÚltimo error: {s['error'].strip().splitlines()[-1][:200]}" if s.get("error") else ""
            problemas[f"latido:{comp}"] = (f"{NOMBRES.get(comp, comp)} parado",
                                           f"Último latido bueno {hace} (límite {lim} min).{err}")
    return problemas


def _limitador(c) -> dict:
    problemas = {}
    for l in c.execute("select clave, pausado_hasta from limitador where pausado_hasta > now()").fetchall():
        hasta = l["pausado_hasta"].astimezone(ahora_madrid().tzinfo).strftime("%H:%M")
        problemas[f"limitador:{l['clave']}"] = (f"{l['clave'].capitalize()} en pausa",
                                                f"El limitador está frenado hasta las {hasta} (403/429/captcha).")
    return problemas


def _sin_anuncios(c, ahora) -> dict:
    h = ahora.astimezone(ahora_madrid().tzinfo).hour
    if h < 8:
        return {}
    if not c.execute("select 1 from salud where componente='radar'").fetchone():
        return {}
    n = c.execute("select count(*) n from anuncios where primera_vez > %s",
                  (ahora - timedelta(minutes=30),)).fetchone()["n"]
    if n == 0:
        return {"sin_anuncios": ("Sin anuncios nuevos",
                                 "En los últimos 30 min no ha entrado ni un anuncio nuevo.")}
    return {}


def _errores(c, ahora) -> dict:
    """Cuenta los fallo() nuevos que ve en cada vuelta (cambia salud.ultimo_error)."""
    problemas = {}
    vistos = leer_estado("vigilante_errores", {}) or {}
    for s in c.execute("select componente, ultimo_error, error from salud where ultimo_error is not null"):
        comp, ts = s["componente"], _iso(s["ultimo_error"])
        reg = vistos.setdefault(comp, {"ultimo": None, "marcas": []})
        if reg["ultimo"] != ts:
            if reg["ultimo"] is not None:            # la primera vez solo se apunta
                reg["marcas"].append(ts)
            reg["ultimo"] = ts
        corte = _iso(ahora - timedelta(minutes=15))
        reg["marcas"] = [m for m in reg["marcas"] if m > corte]
        if len(reg["marcas"]) >= ERRORES_PICO:
            ult = (s["error"] or "").strip().splitlines()[-1:] or [""]
            problemas[f"errores:{comp}"] = (f"Muchos errores en {NOMBRES.get(comp, comp)}",
                                            f"{len(reg['marcas'])} fallos en 15 min. Último: {ult[0][:200]}")
    poner_estado("vigilante_errores", vistos)
    n = c.execute("select count(*) n from tareas where estado='error' and terminada_en > %s",
                  (ahora - timedelta(hours=1),)).fetchone()["n"]
    if n >= TAREAS_ERROR_PICO:
        problemas["errores:tareas_cola"] = ("Tareas fallando", f"{n} tareas en error en la última hora.")
    # 404: desaparecidos en la última hora contra la media por hora de la última semana
    r = c.execute("""select count(*) filter (where en > %(h1)s) as hora,
                            count(*) filter (where en > %(d7)s) / 168.0 as media
                       from historial where tipo='desaparecido' and en > %(d7)s""",
                  {"h1": ahora - timedelta(hours=1), "d7": ahora - timedelta(days=7)}).fetchone()
    if r["hora"] >= DESAPARECIDOS_MIN and r["hora"] > 5 * float(r["media"] or 0):
        problemas["pico_404"] = ("Pico de anuncios desaparecidos",
                                 f"{r['hora']} anuncios dados por desaparecidos (404) en 1 h; lo normal son "
                                 f"~{round(float(r['media'] or 0))}. ¿Wallapop nos bloquea o cambió algo?")
    return problemas


def _datos_raros(c, ahora) -> dict:
    problemas = {}
    hoy = ahora.astimezone(ahora_madrid().tzinfo).date()
    raros = c.execute("""
        select f.nombre, p.grado, p.mediana, ay.mediana as ayer
          from precios p join fichas f on f.id = p.ficha_id
          left join precios ay on ay.ficha_id = p.ficha_id and ay.grado = p.grado and ay.fecha = p.fecha - 1
         where p.fecha = %(hoy)s and p.mediana is not null
           and (p.mediana < %(min)s or p.mediana > %(max)s
                or (ay.mediana > 0 and p.n_comparables >= 5 and ay.n_comparables >= 5
                    and abs(p.mediana - ay.mediana) / ay.mediana > %(salto)s))
         order by f.nombre limit 10""",
        {"hoy": hoy, "min": PRECIO_ABSURDO[0], "max": PRECIO_ABSURDO[1], "salto": SALTO_PRECIO}).fetchall()
    if raros:
        lineas = [f"{r['nombre']} {r['grado']}: {round(float(r['mediana']))} €"
                  + (f" (ayer {round(float(r['ayer']))} €)" if r["ayer"] else "") for r in raros]
        problemas["precios_raros"] = ("Precios raros", "Revisa estas medianas:\n" + "\n".join(lineas))
    # caída brusca de activos: muestra cada vuelta, compara con la de hace ~1 h
    activos = c.execute("select count(*) n from anuncios where estado='activo'").fetchone()["n"]
    muestras = [m for m in (leer_estado("vigilante_activos", []) or [])
                if m[0] > _iso(ahora - timedelta(hours=3))]
    hace_1h = [m for m in muestras if m[0] <= _iso(ahora - timedelta(minutes=55))]
    if hace_1h:
        antes = hace_1h[-1][1]
        if antes - activos >= CAIDA_ACTIVOS_MIN and (antes - activos) / antes > CAIDA_ACTIVOS_PCT:
            problemas["caida_activos"] = ("Caída brusca de anuncios activos",
                                          f"Activos: {antes} hace 1 h → {activos} ahora.")
    if not muestras or muestras[-1][0] < _iso(ahora - timedelta(minutes=5)):
        muestras.append([_iso(ahora), activos])
    poner_estado("vigilante_activos", muestras)
    return problemas


def comprobar(ahora=None) -> dict:
    """Problemas activos ahora: {clave: (titulo, detalle)}."""
    with conn() as c:
        ahora = ahora or c.execute("select now() n").fetchone()["n"]
        problemas = {}
        for paso in (lambda: _latidos(c, ahora), lambda: _limitador(c), lambda: _sin_anuncios(c, ahora),
                     lambda: _errores(c, ahora), lambda: _datos_raros(c, ahora)):
            problemas.update(paso())
    return problemas


def _duracion(desde, hasta) -> str:
    m = int((hasta - desde).total_seconds() // 60)
    return f"{m} min" if m < 120 else f"{m // 60} h {m % 60} min"


def vigilar(ahora=None) -> dict:
    """Abre/cierra incidentes y encola sus avisos. Devuelve {"abiertos":[..],"nuevos":[..],"cerrados":[..]}."""
    problemas = comprobar(ahora)
    nuevos, cerrados = [], []
    with conn() as c:
        ahora = ahora or c.execute("select now() n").fetchone()["n"]
        abiertos = {r["clave"]: r for r in c.execute("select * from avisos_incidentes where abierto")}
        for clave, (titulo, detalle) in problemas.items():
            if clave in abiertos:
                c.execute("update avisos_incidentes set limpio_veces=0, detalle=%s where clave=%s", (detalle, clave))
                continue
            c.execute("""insert into avisos_incidentes(clave, titulo, detalle, desde) values (%s,%s,%s,%s)
                         on conflict (clave) do update set abierto=true, desde=excluded.desde, hasta=null,
                           titulo=excluded.titulo, detalle=excluded.detalle, limpio_veces=0,
                           veces=avisos_incidentes.veces+1""", (clave, titulo, detalle, ahora))
            nuevos.append(clave)
        for clave, inc in abiertos.items():
            if clave in problemas:
                continue
            if inc["limpio_veces"] + 1 < VUELTAS_PARA_CERRAR:
                c.execute("update avisos_incidentes set limpio_veces=limpio_veces+1 where clave=%s", (clave,))
                continue
            c.execute("update avisos_incidentes set abierto=false, hasta=%s, limpio_veces=0 where clave=%s",
                      (ahora, clave))
            cerrados.append((clave, inc))
    for clave in nuevos:
        titulo, detalle = problemas[clave]
        aviso_sistema(titulo, detalle, tipo="vigilante", incidente=clave)
    for clave, inc in cerrados:
        limpio = inc["titulo"]
        aviso_sistema(f"Recuperado: {limpio}", f"Ha durado {_duracion(inc['desde'], ahora)}.",
                      tipo="vigilante", incidente=clave, recuperado=True)
    with conn() as c:
        abiertos = [r["clave"] for r in c.execute("select clave from avisos_incidentes where abierto order by desde")]
    return {"abiertos": abiertos, "nuevos": nuevos, "cerrados": [k for k, _ in cerrados]}


def incidentes_abiertos() -> list[dict]:
    with conn() as c:
        return c.execute("select * from avisos_incidentes where abierto order by desde").fetchall()


def ping_externo(abiertos: list[str]) -> bool:
    """Ping a HEALTHCHECK_URL (healthchecks.io o similar). /fail si hay incidentes abiertos."""
    url = env("HEALTHCHECK_URL").rstrip("/")
    if not url:
        return False
    try:
        if abiertos:
            httpx.post(url + "/fail", content=("Incidentes: " + ", ".join(abiertos)).encode(), timeout=10)
        else:
            httpx.get(url, timeout=10)
        return True
    except httpx.HTTPError as e:
        log.warning("ping externo falló: %s", e)
        return False
