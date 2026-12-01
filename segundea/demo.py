"""Modo demo:  python -m segundea demo

Llena una base VACÍA (o de demo) con anuncios inventados de consolas, móviles y Lego y ejecuta la tubería real
(normalizar -> ventas -> precios -> oportunidades -> negociador en borrador), para ver la web y la API funcionando
sin Wallapop, sin claves y sin datos de nadie. Todo lo que hay en la base después es ficticio: títulos, precios,
ciudades, vendedores (demo-v*), compradores, envíos y contabilidad.

Seguridad: BORRA las tablas de datos antes de sembrar. Solo se ejecuta si el nombre de la base contiene «demo»
o si SEGUNDEA_DEMO=1. En modo demo el negociador queda en 'borrador' y la compra automática apagada.
"""
import datetime as dt
import json
import os
import random
import sys

from .config import DATABASE_URL
from .db import conn, poner_ajuste

AHORA = dt.datetime.now(dt.timezone.utc)
J = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731


def dias(d: float, h: float = 0) -> dt.datetime:
    return AHORA - dt.timedelta(days=d, hours=h)


def iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def es_demo() -> bool:
    nombre = DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]
    return "demo" in nombre or os.environ.get("SEGUNDEA_DEMO") == "1"


# ───────────── catálogo inventado ─────────────
# (nicho, títulos posibles, precio de mercado en grado B, ventas relativas)
PRODUCTOS = [
    ("consolas", ["PS5 digital con mando", "Playstation 5 Digital Edition", "PS5 digital poco uso"], 315, 1.4),
    ("consolas", ["PS5 con lector de discos", "Playstation 5 lector + 2 juegos", "PS5 estándar con caja"], 365, 1.2),
    ("consolas", ["Nintendo Switch OLED blanca", "Switch OLED con funda", "Nintendo Switch OLED neón"], 225, 1.5),
    ("consolas", ["Switch Lite turquesa", "Nintendo Switch Lite gris", "Switch Lite coral con cargador"], 115, 1.6),
    ("consolas", ["Steam Deck OLED 512GB", "Steam Deck OLED 512 con funda oficial"], 455, 0.8),
    ("consolas", ["Xbox Series S 512gb", "Xbox Series S como nueva", "Xbox Series S + mando"], 175, 1.0),
    ("consolas", ["Mando PS5 DualSense blanco", "DualSense original PS5", "Mando PS5 dualsense"], 38, 1.8),
    ("moviles", ["iPhone 13 128GB medianoche libre", "iPhone 13 128gb azul", "iPhone 13 128 GB blanco"], 330, 1.6),
    ("moviles", ["iPhone 14 Pro 256gb morado", "iPhone 14 Pro 256GB negro espacial"], 610, 1.0),
    ("moviles", ["Samsung Galaxy S23 128gb negro", "Galaxy S23 128GB crema"], 345, 1.0),
    ("moviles", ["Google Pixel 8 128gb obsidiana", "Pixel 8 128GB libre"], 335, 0.7),
    ("moviles", ["iPad 9 generación 64gb wifi", "iPad 10,2 9ª gen 64GB wifi"], 205, 1.2),
    ("lego", ["Lego 75192 Millennium Falcon UCS", "Lego Star Wars 75192 Halcón Milenario"], 640, 0.5),
    ("lego", ["Lego Technic 42115 Lamborghini Sian", "Lego 42115 Lamborghini"], 290, 0.6),
    ("lego", ["Lego 10497 Galaxy Explorer", "Lego Icons 10497 Galaxy Explorer"], 78, 0.9),
]

ESTADOS = {
    # grado buscado: (factor de precio, descripciones que lo dicen)
    "A": (1.09, ["Como nueva, casi sin uso. Con caja y todo lo original.", "Impecable, sin un rasguño, con factura."]),
    "B": (1.00, ["Funciona perfecta, alguna marca de uso normal.", "Buen estado, pequeños roces que no se notan."]),
    "C": (0.88, ["Tiene bastantes marcas y rayadas pero funciona bien.", "Estética regular, funciona todo."]),
}
DESC_ARREGLO = {
    "consolas": ("El joystick izquierdo tiene drift, el resto va bien.", "Hace ruido el ventilador, funciona."),
    "moviles": ("Sin cargador, solo el móvil.",),
    "lego": ("Falta alguna pieza pequeña, el resto completo.",),
}
EXTRAS = ["La vendo porque ya casi no la uso.", "Entrego en mano por la zona o envío por la app.",
          "Tiene {m} meses.", "Comprada en tienda hace {m} meses, con ticket.", "Solo la he usado en casa.",
          "Me ha tocado otra igual en un sorteo.", "No acepto cambios.", "Precio algo negociable.",
          "Funciona todo, probada ayer.", "Viene con su caja original.", "Le he cambiado la funda hace poco.",
          "Si te interesa escríbeme por aquí.", "La cuido mucho, sin golpes.", "Regalo de cumpleaños, la estreno poco."]
CIUDADES = [("Barcelona", 41.39, 2.17), ("Badalona", 41.45, 2.25), ("Sabadell", 41.55, 2.11),
            ("Terrassa", 41.56, 2.01), ("Mataró", 41.54, 2.44), ("Girona", 41.98, 2.82),
            ("Madrid", 40.42, -3.70), ("Valencia", 39.47, -0.38), ("Zaragoza", 41.65, -0.89),
            ("Sevilla", 37.39, -5.98)]


def _limpiar(c) -> None:
    c.execute("""truncate conversaciones_venta, envios, gastos, correcciones, oportunidades, oportunidades_descartes,
                 negociaciones, stock, ventas, precios, externos, historial, anuncios, fichas, vendedores, avisos,
                 tareas, push_tokens, asistente_mensajes, salud restart identity cascade""")


def _vendedores(c, n: int) -> list[str]:
    ids = []
    for i in range(n):
        vid = f"demo-v{i:03d}"
        sin = random.random() < 0.12
        c.execute("""insert into vendedores (id, valoraciones, nota, vendidos, compras, publicados, denuncias, top)
                     values (%s,%s,%s,%s,%s,%s,0,false)""",
                  (vid, 0 if sin else random.randint(3, 180), 0 if sin else round(random.uniform(4.2, 5.0), 1),
                   0 if sin else random.randint(2, 120), random.randint(0, 40), random.randint(1, 60)))
        ids.append(vid)
    return ids


def anuncios_inventados(c) -> int:
    vendedores = _vendedores(c, 140)
    n = 0
    for p, (nicho, titulos, base, ritmo) in enumerate(PRODUCTOS):
        total = int(26 * ritmo) + 8
        for k in range(total):
            n += 1
            aid = f"wallapop:demo{n:05d}"
            r = random.random()
            if r < 0.07 and nicho in DESC_ARREGLO:
                desc, factor = random.choice(DESC_ARREGLO[nicho]), 0.72
            else:
                grado = random.choices("ABC", weights=(3, 5, 2))[0]
                factor, descs = ESTADOS[grado]
                desc = random.choice(descs)
            mercado = base * factor
            terminado = k < total * 0.55
            if terminado:
                precio = round(mercado * random.uniform(0.92, 1.06))
            elif random.random() < 0.22:                     # algún chollo
                precio = round(mercado * random.uniform(0.6, 0.82))
            else:
                precio = round(mercado * random.uniform(0.9, 1.2))
            ciudad, lat, lon = random.choice(CIUDADES)
            desc = " ".join([desc] + [x.format(m=random.randint(2, 30)) for x in random.sample(EXTRAS, 2)])
            fotos = [f"/demo/{nicho}-{i}.svg" for i in random.sample([1, 2, 3], 3)] + ["/demo/" + nicho + "-1.svg"] * random.randint(0, 2)
            publicado = dias(random.uniform(2, 50) if terminado else random.uniform(0, 12))
            estado, fin = "activo", None
            if terminado:
                fin = min(publicado + dt.timedelta(days=random.uniform(1, 16)), dias(0, 2))
                estado = random.choices(["vendido", "reservado", "desaparecido"], weights=(6, 1, 3))[0]
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, descripcion, precio, precio_inicial,
                           vendedor_id, ciudad, lat, lon, envio, imagenes, url, publicado_en, modificado_en,
                           primera_vez, ultima_vez, ultima_revision, estado, fin_en, vistas, favoritos, raw)
                         values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                      (aid, f"demo{n:05d}", nicho, random.choice(titulos), desc, precio,
                       precio + random.choice([0, 0, 0, 10, 20]), random.choice(vendedores), ciudad,
                       lat + random.uniform(-0.03, 0.03), lon + random.uniform(-0.03, 0.03), random.random() < 0.8,
                       J(fotos),
                       f"https://example.com/demo/anuncio/{n}", publicado, publicado, publicado,
                       fin or AHORA, fin or AHORA, estado, fin, random.randint(10, 600), random.randint(0, 40),
                       J({"demo": True})))
    return n


def stock_y_envios(c) -> dict:
    fichas = c.execute("""select f.id, f.nombre, a.id as anuncio_id, a.precio
                          from fichas f join lateral (select * from anuncios x where x.ficha_id = f.id
                                                       and x.grado is not null order by x.id limit 1) a on true
                          order by f.id""").fetchall()
    plan = (["en_camino"] * 3 + ["en_casa"] * 2 + ["arreglando"] + ["fotos"] * 2 + ["publicado"] * 4
            + ["vendido"] * 9)
    fichas = (fichas * 3)[:len(plan)]
    random.shuffle(fichas)
    ids: dict[str, list[int]] = {}
    for i, (estado, f) in enumerate(zip(plan, fichas)):
        compra = max(20, round(float(f["precio"]) * random.uniform(0.6, 0.8)))
        env, arr = random.choice([0, 5, 7]), random.choice([0, 0, 0, 5, 8])
        est = round(compra * random.uniform(0.15, 0.35))
        comprado = dias(random.uniform(3, 100) if estado == "vendido" else random.uniform(1, 25))
        pub = precio_venta = vendido_en = publicado_en = None
        plataformas, bajadas = [], []
        if estado in ("publicado", "vendido"):
            pub = round((compra + env + arr + est) * 1.12)
            publicado_en = comprado + dt.timedelta(days=random.uniform(2, 5))
            plataformas = [{"plataforma": "wallapop", "url": f"https://example.com/demo/mio/{i}",
                            "item_id": f"demo-mio-{i}", "precio": pub, "desde": iso(publicado_en)}]
            if estado == "publicado" and i % 2 == 0:
                publicado_en = dias(19)
                bajadas = [{"precio": pub, "antes": pub + 15, "en": iso(dias(8))}]
        if estado == "vendido":
            vendido_en = min(publicado_en + dt.timedelta(days=random.uniform(2, 15)), dias(0, 3))
            precio_venta = pub - random.choice([0, 0, 5, 10])
        r = c.execute("""insert into stock (anuncio_id, ficha_id, titulo, grado, estado, comprado_en, precio_compra,
                           coste_envio, coste_arreglo, arreglo_id, beneficio_estimado, precio_publicado, publicado_en,
                           vendido_en, precio_venta, comision, envio_venta, plataformas, bajadas, notas)
                         values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,0,%s,%s,%s) returning id""",
                      (f["anuncio_id"], f["id"], f["nombre"], random.choice("ABBC"), estado, comprado, compra, env, arr,
                       "limpieza_estetica" if arr else None, est, pub, publicado_en, vendido_en, precio_venta,
                       J(plataformas), J(bajadas),
                       "Joystick izquierdo con drift, pieza pedida" if estado == "arreglando" else None)).fetchone()
        ids.setdefault(estado, []).append(r["id"])

    def envio(sid, sentido, estado, **k):
        cols = "".join(f", {x}" for x in k)
        c.execute(f"insert into envios (stock_id, sentido, estado{cols}) values (%s, %s, %s{', %s' * len(k)})",
                  (sid, sentido, estado, *k.values()))

    camino, v = ids["en_camino"], ids["vendido"]
    envio(camino[0], "entrada", "en_transito", transportista="Correos", seguimiento="DEMO0000000001",
          enviado_en=dias(1, 5), coste=7)
    envio(camino[1], "entrada", "pendiente", coste=5)
    envio(camino[2], "entrada", "incidencia", transportista="InPost", seguimiento="DEMO0000000002",
          enviado_en=dias(6), notas="Lleva 5 días sin moverse en el punto de origen")
    envio(ids["en_casa"][0], "entrada", "entregado", transportista="SEUR", seguimiento="DEMO0000000003",
          enviado_en=dias(5), entregado_en=dias(3))
    envio(v[0], "salida", "pendiente", plazo_envio=AHORA + dt.timedelta(hours=9))
    envio(v[1], "salida", "preparando", plazo_envio=AHORA + dt.timedelta(days=2, hours=4))
    envio(v[2], "salida", "enviado", transportista="Correos", seguimiento="DEMO0000000004",
          enviado_en=dias(0, 20), plazo_envio=dias(1))
    envio(v[3], "salida", "entregado", transportista="Correos", seguimiento="DEMO0000000005",
          enviado_en=dias(4), entregado_en=dias(2, 4))
    for j, sid in enumerate(v[4:]):
        envio(sid, "salida", "confirmado", transportista="SEUR", seguimiento=f"DEMO00000001{j:02d}",
              enviado_en=dias(30), entregado_en=dias(28), confirmado_en=dias(27))
    for concepto, cat, imp, iva in [("Pasta térmica y alcohol isopropílico", "material", 18.5, 3.21),
                                    ("Cajas y burbuja para envíos", "envios", 24.0, 4.17),
                                    ("Destornilladores de precisión", "herramientas", 32.9, 5.71)]:
        c.execute("""insert into gastos (fecha, concepto, categoria, importe, iva_soportado, proveedor)
                     values (%s,%s,%s,%s,%s,'Tienda de ejemplo')""", (dias(random.uniform(3, 40)).date(), concepto,
                                                                       cat, imp, iva))
    return ids


def negociaciones(c) -> int:
    """Negociaciones en distintos estados con mensajes de ejemplo; todo en modo borrador."""
    ops = c.execute("""select o.anuncio_id, o.apertura, o.maximo, o.precio_compra from oportunidades o
                       where o.estado in ('nueva','vista') order by o.nota desc limit 4 offset 2""").fetchall()
    estados = ["ofertado", "contraoferta", "humano", "cerrada"]
    for i, (o, est) in enumerate(zip(ops, estados)):
        ap = float(o["apertura"] or float(o["precio_compra"]) * 0.8)
        mx = float(o["maximo"] or float(o["precio_compra"]) * 0.9)
        medio = round((ap + mx) / 2)
        t0 = dias(0, 6 + i * 3)
        m = [{"de": "bot", "texto": "Hola! ¿Sigue disponible? ¿Funciona todo bien?", "en": iso(t0), "enviado": True},
             {"de": "vendedor", "texto": "Sí, va perfecto. Alguna marca de uso.",
              "en": iso(t0 + dt.timedelta(minutes=40)), "enviado": True},
             {"de": "bot", "texto": f"Te ofrezco {round(ap)} € con envío por Wallapop, lo compro ahora.",
              "en": iso(t0 + dt.timedelta(minutes=55)), "enviado": True}]
        if est != "ofertado":
            m.append({"de": "vendedor", "texto": f"Por {round(float(o['precio_compra']) - 5)} te lo dejo.",
                      "en": iso(t0 + dt.timedelta(hours=2)), "enviado": True})
        if est == "contraoferta":
            m.append({"de": "bot", "texto": f"Puedo llegar a {medio} €, es lo máximo. Si te cuadra lo compro hoy.",
                      "en": iso(t0 + dt.timedelta(hours=2, minutes=5)), "enviado": False})
        if est == "cerrada":
            m.append({"de": "pau", "texto": f"Hecho, {medio} €.", "en": iso(t0 + dt.timedelta(hours=3)),
                      "enviado": True})
        c.execute("""insert into negociaciones (anuncio_id, estado, modo, apertura, maximo, precio_actual,
                       precio_acordado, mensajes, motivo_humano, creada_en, actualizada_en)
                     values (%s,%s,'borrador',%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (o["anuncio_id"], est, ap, mx, medio, medio if est == "cerrada" else None, J(m),
                   "Pregunta si se puede quedar en persona" if est == "humano" else None, t0,
                   t0 + dt.timedelta(hours=3)))
        c.execute("update oportunidades set estado = 'negociando' where anuncio_id = %s", (o["anuncio_id"],))
    return len(ops)


def chats_venta(c, ids) -> None:
    pubs = ids["publicado"]
    filas = [
        (pubs[0], "comprador_demo_1", "oferta", 0, [("comprador", "Hola, ¿lo dejarías en {p0}?"),
                                                    ("bot", "Hola! Por {p0} no puedo, te lo dejo en {p2} € con envío.", False)]),
        (pubs[1], "comprador_demo_2", "abierta", 1, [("comprador", "¿Sigue disponible? ¿Qué incluye?"),
                                                     ("bot", "Hola! Sí, sigue disponible. Incluye todo lo de las fotos y el cable de carga.", True)]),
        (pubs[2], "comprador_demo_3", "humano", 2, [("comprador", "¿Me pasas tu WhatsApp y lo hablamos?")]),
        (pubs[3], "comprador_demo_4", "acordada", 3, [("comprador", "Te doy {p1}"),
                                                      ("bot", "Hecho, {p1} € por Wallapop. Gracias!", True)]),
    ]
    for sid, comprador, estado, k, msgs in filas:
        pub = float(c.execute("select precio_publicado from stock where id = %s", (sid,)).fetchone()["precio_publicado"])
        p0, p1, p2 = round(pub * 0.75), round(pub * 0.92), round(pub * 0.95)
        t0 = dias(0, 2 + k * 5)
        m = []
        for j, x in enumerate(msgs):
            m.append({"de": x[0], "texto": x[1].format(p0=p0, p1=p1, p2=p2), "en": iso(t0 + dt.timedelta(minutes=10 * j)),
                      "enviado": True if x[0] == "comprador" else x[2]})
        c.execute("""insert into conversaciones_venta (stock_id, plataforma, conversacion_id, comprador, estado,
                       precio_ofrecido, precio_acordado, precio_actual, mensajes, motivo_humano, programado_para,
                       creada_en, actualizada_en) values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (sid, f"demo-{sid}-{k}", comprador, estado, p0 if k == 0 else p1 if k == 3 else None,
                   p1 if estado == "acordada" else None, p2 if k == 0 else None, J(m),
                   "Pide pasar a WhatsApp: nunca fuera de Wallapop" if estado == "humano" else None,
                   AHORA + dt.timedelta(minutes=25) if k == 0 else None, t0, t0 + dt.timedelta(minutes=30)))


def avisos_y_salud(c) -> None:
    for tipo, t, cu, h in [("chollo", "Chollo nuevo con nota alta", "Mira la lista de chollos.", 1),
                           ("trato", "El vendedor ha contestado", "Hay una contraoferta pendiente de aprobar.", 3),
                           ("envio", "Plazo de envío: menos de 24 h", "Tienes un paquete por mandar hoy.", 4)]:
        c.execute("insert into avisos (tipo, titulo, cuerpo, creado_en) values (%s,%s,%s,%s)", (tipo, t, cu, dias(0, h)))
    for comp in ("radar", "motor", "tareas", "avisos", "negociador", "atencion"):
        c.execute("""insert into salud (componente, ultimo_ok, datos) values (%s, now(), %s)
                     on conflict (componente) do update set ultimo_ok = now(), datos = excluded.datos""",
                  (comp, J({"demo": True})))


def main(_args=None) -> None:
    if not es_demo():
        sys.exit("El modo demo BORRA los datos: solo contra una base cuyo nombre contenga «demo» "
                 "(o con SEGUNDEA_DEMO=1).")
    random.seed(20261201)
    from . import migrar
    migrar.main([])
    with conn() as c:
        _limpiar(c)
        n = anuncios_inventados(c)
    print("anuncios inventados:", n)
    for clave, valor in [("negociador_modo", "borrador"), ("compra_auto", False), ("ia_activa", False)]:
        poner_ajuste(clave, valor)

    from . import mercado, normalizar, oportunidades
    from .motor import _descartar_no_producto
    while normalizar.normalizar_pendientes(500):
        pass
    _descartar_no_producto()
    print("ventas detectadas:", mercado.detectar_ventas())
    print("precios calculados:", mercado.recalcular())
    total = 0
    while (k := oportunidades.puntuar_pendientes()):
        total += k
    print("oportunidades puntuadas:", total)

    # el negociador real prepara la apertura y el primer mensaje (en borrador: no se envía nada)
    from . import negociador
    with conn() as c:
        top = c.execute("""select anuncio_id from oportunidades where estado in ('nueva','vista')
                           order by nota desc limit 2""").fetchall()
    for o in top:
        negociador.preparar(o["anuncio_id"])
    with conn() as c:
        ids = stock_y_envios(c)
        print("negociaciones de ejemplo:", negociaciones(c) + len(top))
        chats_venta(c, ids)
        avisos_y_salud(c)
        resumen = c.execute("select estado, count(*) as n from oportunidades group by 1 order by 1").fetchall()
    print("oportunidades por estado:", {r["estado"]: r["n"] for r in resumen})
    print("Demo lista. Arranca la API con:  python -m segundea api")
