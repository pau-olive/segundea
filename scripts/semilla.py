"""Carga una MUESTRA de anuncios reales de Wallapop en la base (solo para desarrollo).
No es el radar: no hace seguimiento. Uso:  python scripts/semilla.py [paginas]"""
import json
import sys
from datetime import datetime, timezone

import httpx

from segundea.db import conn
from segundea.limitador import esperar_turno

H = {"X-DeviceOS": "0", "Accept": "application/json",
     "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
     "Origin": "https://es.wallapop.com", "Referer": "https://es.wallapop.com/"}
URL = "https://api.wallapop.com/api/v3/search"


def ts(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else None


def guardar(c, b, it):
    loc = it.get("location") or {}
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, busqueda_id, titulo, descripcion, precio,
                   precio_inicial, categoria_id, vendedor_id, ciudad, cp, region, lat, lon, envio, imagenes, url,
                   publicado_en, modificado_en, estado, raw)
                 values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb)
                 on conflict (id) do nothing""",
              ("wallapop:" + it["id"], it["id"], b["nicho"], b["id"], it["title"], it.get("description"),
               it["price"]["amount"], it["price"]["amount"], it.get("category_id"), it.get("user_id"),
               loc.get("city"), loc.get("postal_code"), loc.get("region"), loc.get("latitude"), loc.get("longitude"),
               (it.get("shipping") or {}).get("user_allows_shipping"),
               json.dumps([i["urls"]["medium"] for i in it.get("images", [])]),
               "https://es.wallapop.com/item/" + it.get("web_slug", it["id"]),
               ts(it.get("created_at")), ts(it.get("modified_at")),
               "reservado" if (it.get("reserved") or {}).get("flag") else "activo", json.dumps(it)))


def main():
    paginas = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    with conn() as c:
        busq = c.execute("select * from busquedas where activa").fetchall()
    total = 0
    with httpx.Client(headers=H, timeout=20) as h:
        for b in busq:
            params = {"keywords": b["keywords"], "latitude": 41.3874, "longitude": 2.1686,
                      "order_by": "newest", "source": "search_box"}
            for _ in range(paginas):
                esperar_turno("wallapop")
                r = h.get(URL, params=params)
                if r.status_code != 200:
                    print("HTTP", r.status_code, b["keywords"]); break
                d = r.json()
                items = d["data"]["section"]["payload"]["items"]
                with conn() as c:
                    for it in items:
                        guardar(c, b, it)
                total += len(items)
                nxt = (d.get("meta") or {}).get("next_page")
                if not nxt:
                    break
                params = {"next_page": nxt}
            print(b["nicho"], b["keywords"], "→ total", total, flush=True)


if __name__ == "__main__":
    main()
