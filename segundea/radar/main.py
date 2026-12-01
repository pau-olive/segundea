"""Bucle del radar:  python -m segundea radar [--minutos N] [--sin-barrido] [--una-vuelta]

Cada vuelta, por prioridad:
  1. novedades: búsquedas activas vencidas según `cada_seg` (orden newest; corta al llegar a lo ya visto)
  1b. nuestros anuncios de venta (stock.plataformas), cada hora
  2. detalle + foto_hash de los anuncios nuevos de la última hora
  3. seguimiento de los vencidos (`proxima_revision`), primero los que tienen oportunidad/negociación
  3b. resto de la cola de detalle (altas antiguas sin detalle)
  3c. reputación de los vendedores de oportunidades visibles (sin datos o > 24 h), unos pocos por vuelta
  4. barrido semanal profundo de una búsqueda (unas páginas por vuelta)
Los pasos 3, 3b y 4 solo gastan turno si al limitador le sobran fichas (deja sitio a los botones).
Nunca muere: cualquier error se registra en `salud` y se sigue tras una espera.
"""
import argparse
import faulthandler
import signal
import time
from datetime import datetime, timezone

from .. import limitador, salud
from ..db import conn
from . import busqueda, propios, seguimiento, vendedores, wallapop

PAG_NOVEDADES = 5          # máximo de páginas por búsqueda en novedades
DETALLES_VUELTA = 15
SEGUIMIENTO_VUELTA = 20
BARRIDO_PAGINAS = 25       # profundidad del barrido semanal (40 anuncios por página)
BARRIDO_VUELTA = 4         # páginas de barrido por vuelta
BARRIDO_CADA = "7 days"
HOLGURA_SEGUIMIENTO = 2.0  # fichas mínimas en el limitador para gastar en seguimiento
HOLGURA_BARRIDO = 4.0
VENDEDORES_VUELTA = 5      # reputación de vendedores por vuelta (poca prioridad: solo con fichas de sobra)
HOLGURA_VENDEDORES = 3.0


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def fichas_libres() -> tuple[float, bool]:
    with conn() as c:
        r = c.execute("""select least(capacidad, tokens + extract(epoch from now()-actualizado)*por_segundo) as t,
                                coalesce(pausado_hasta > now(), false) as p
                         from limitador where clave='wallapop'""").fetchone()
    return float(r["t"]), bool(r["p"])


def esperar_holgura(minimo: float, max_seg: float = 30) -> bool:
    """Espera a que el limitador tenga al menos `minimo` fichas. False si no llega a tiempo."""
    fin = time.monotonic() + max_seg
    while time.monotonic() < fin:
        t, pausado = fichas_libres()
        if pausado:
            raise limitador.Pausado("wallapop pausado")
        if t >= minimo:
            return True
        time.sleep(min(5.0, (minimo - t) / 0.8 + 0.2))
    return False


def busquedas_vencidas() -> list[dict]:
    with conn() as c:
        return c.execute("""select * from busquedas where activa and plataforma='wallapop'
                              and (ultima_vez is null or ultima_vez + make_interval(secs => cada_seg) <= now())
                            order by ultima_vez nulls first""").fetchall()


def novedades(est: dict) -> None:
    for b in busquedas_vencidas():
        try:
            r = busqueda.recorrer(b["keywords"], b["nicho"], b["id"], PAG_NOVEDADES, parar_en_vistos=True,
                                  fila_busqueda=b)
        except (limitador.Pausado, wallapop.Frenado):
            raise
        except Exception as e:
            salud.fallo("radar", e)
            log("error en búsqueda", b["keywords"], type(e).__name__, e)
            continue
        with conn() as c:
            c.execute("update busquedas set ultima_vez=now() where id=%s", (b["id"],))
        est["busquedas"] += 1
        est["paginas"] += r["paginas"]
        est["nuevos"] += len(r["nuevos"])
        est["cambios_busqueda"] += r["cambios"]
        if r["nuevos"] or r["cambios"]:
            log(f"[{b['nicho']}] {b['keywords']!r}: {len(r['nuevos'])} nuevos, {r['cambios']} cambios, "
                f"{r['paginas']} pág.")


REVISIONES_ASEGURADAS = 8  # 13/11: mínimo por llamada antes de ceder a las búsquedas (si no, nunca revisaba)


def _revisar_lista(ids: list[str], est: dict, clave: str, holgura: float | None) -> None:
    for n, aid in enumerate(ids):
        if holgura is not None and not esperar_holgura(holgura):
            break
        if n >= REVISIONES_ASEGURADAS and busquedas_vencidas():       # las novedades mandan, tras lo asegurado
            break
        try:
            r = seguimiento.revisar_uno(aid)
        except (limitador.Pausado, wallapop.Frenado):
            raise
        except Exception as e:
            salud.fallo("seguimiento", e)
            log("error revisando", aid, type(e).__name__, e)
            continue
        est[clave] += 1
        est["cambios_revision"] += r["cambios"]
        if not r["existe"]:
            est["desaparecidos"] += 1


def reputacion(est: dict) -> None:
    """Paso 3c: estadísticas de los vendedores de oportunidades visibles (ver radar/vendedores.py)."""
    for vid in vendedores.pendientes(VENDEDORES_VUELTA):
        if not esperar_holgura(HOLGURA_VENDEDORES):     # 13/11: sin esperar a que no haya búsquedas vencidas
            return
        try:
            vendedores.revisar_uno(vid)
        except (limitador.Pausado, wallapop.Frenado):
            raise
        except Exception as e:
            salud.fallo("seguimiento", e)
            log("error en vendedor", vid, type(e).__name__, e)
            continue
        est["vendedores"] += 1


_barrido: dict = {}    # búsqueda en curso: {"b": fila, "siguiente": token, "hechas": n}


def barrido(est: dict) -> None:
    global _barrido
    if not _barrido:
        with conn() as c:
            b = c.execute(f"""select * from busquedas where activa and plataforma='wallapop'
                                and (barrido_en is null or barrido_en < now() - interval '{BARRIDO_CADA}')
                              order by barrido_en nulls first, id limit 1""").fetchone()
        if not b:
            return
        _barrido = {"b": b, "siguiente": None, "hechas": 0}
    b = _barrido["b"]
    for _ in range(BARRIDO_VUELTA):
        if not esperar_holgura(HOLGURA_BARRIDO) or busquedas_vencidas():
            return
        r = busqueda.recorrer(b["keywords"], b["nicho"], b["id"], 1, False, b, _barrido["siguiente"])
        _barrido["hechas"] += 1
        _barrido["siguiente"] = r["siguiente"]
        est["nuevos_barrido"] += len(r["nuevos"])
        est["paginas"] += 1
        if not r["siguiente"] or _barrido["hechas"] >= BARRIDO_PAGINAS:
            with conn() as c:
                c.execute("update busquedas set barrido_en=now() where id=%s", (b["id"],))
            log(f"barrido de {b['keywords']!r} hecho: {_barrido['hechas']} páginas")
            _barrido = {}
            return


def vuelta(est: dict, con_barrido: bool = True) -> None:
    novedades(est)
    salud.latido("radar", nuevos=est["nuevos"], busquedas=est["busquedas"])
    try:                                    # nuestros anuncios de venta: cada hora, por delante del resto
        est["propios"] += propios.revisar_vencidos()
    except (limitador.Pausado, wallapop.Frenado):
        raise
    except Exception as e:
        salud.fallo("seguimiento", e)
        log("error en propios:", type(e).__name__, e)
    _revisar_lista(seguimiento.pendientes_detalle(DETALLES_VUELTA, recientes=True), est, "detalles", None)
    # 13/11: la revisión ya NO espera a que no quede ninguna búsqueda vencida (con 55 búsquedas siempre hay
    # alguna a punto y el seguimiento se quedaba a 0 con 6.600 vencidos). Cada vuelta tiene su parte asegurada;
    # el limitador sigue mandando sobre el ritmo total.
    _revisar_lista(seguimiento.vencidos(SEGUIMIENTO_VUELTA), est, "revisados", HOLGURA_SEGUIMIENTO)
    if not busquedas_vencidas():    # cola atrasada de detalles (altas de hace más de 1 h)
        _revisar_lista(seguimiento.pendientes_detalle(DETALLES_VUELTA, recientes=False), est, "detalles",
                       HOLGURA_SEGUIMIENTO)
    reputacion(est)                 # pocos por vuelta; también con su parte asegurada (13/11)
    colas = seguimiento.contar_colas()
    salud.latido("seguimiento", revisados=est["revisados"], detalles=est["detalles"], **colas)
    est["colas"] = colas
    # 12/11: el barrido (anuncios antiguos) ya no espera a vaciar la cola de detalles; si no, nunca arrancaba
    if con_barrido and not busquedas_vencidas():
        barrido(est)


def nuevas_estadisticas() -> dict:
    return {k: 0 for k in ("busquedas", "paginas", "nuevos", "nuevos_barrido", "cambios_busqueda", "detalles",
                           "revisados", "cambios_revision", "desaparecidos", "propios", "vendedores")}


def main(args=None) -> None:
    p = argparse.ArgumentParser(prog="segundea radar")
    p.add_argument("--minutos", type=float, default=0, help="parar tras N minutos (0 = siempre)")
    p.add_argument("--una-vuelta", action="store_true")
    p.add_argument("--sin-barrido", action="store_true")
    a = p.parse_args(args or [])
    faulthandler.register(signal.SIGUSR1)       # kill -USR1 <pid> vuelca dónde está cada hilo
    inicio = time.monotonic()
    total = nuevas_estadisticas()
    ultimo_informe = time.monotonic()
    log("radar en marcha")
    while True:
        est = nuevas_estadisticas()
        t0 = time.monotonic()
        api0 = wallapop.CONTADOR["wallapop"]
        try:
            vuelta(est, not a.sin_barrido)
        except limitador.Pausado as e:
            log("pausa:", e)
            salud.fallo("radar", f"pausado: {e}")
            time.sleep(60)
        except wallapop.Frenado as e:
            log("FRENO:", e)
            time.sleep(60)
        except Exception as e:      # nunca muere
            log("error en la vuelta:", type(e).__name__, e)
            try:
                salud.fallo("radar", e)
            except Exception:
                pass
            time.sleep(30)
        for k in total:
            total[k] += est[k]
        dur = time.monotonic() - t0
        api = wallapop.CONTADOR["wallapop"] - api0
        if api or est["nuevos"]:
            log(f"vuelta {dur:.0f}s: {api} pet. API, {est['nuevos']} nuevos, {est['detalles']} detalles, "
                f"{est['revisados']} revisados, {est['desaparecidos']} desaparecidos, {est['propios']} propios, {est['vendedores']} vendedores, colas={est.get('colas')}")
        transcurrido = time.monotonic() - inicio
        if time.monotonic() - ultimo_informe > 600 or (a.minutos and transcurrido >= a.minutos * 60) or a.una_vuelta:
            mins = max(transcurrido / 60, 1e-6)
            log(f"TOTAL {mins:.1f} min: API {wallapop.CONTADOR['wallapop']} pet. "
                f"({wallapop.CONTADOR['wallapop'] / mins:.1f}/min), CDN {wallapop.CONTADOR['wallapop_cdn']}, {total}")
            ultimo_informe = time.monotonic()
        if a.una_vuelta or (a.minutos and transcurrido >= a.minutos * 60):
            break
        if dur < 5:
            time.sleep(5 - dur)
