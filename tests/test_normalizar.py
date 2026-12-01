"""Pruebas de segundea.normalizar (contra la base de desarrollo segundea_normalizar).

    DATABASE_URL=.../segundea_normalizar PYTHONPATH=. pytest tests/test_normalizar.py
"""
import json
from types import SimpleNamespace

import pytest

from segundea.normalizar import identificar, normalizar_anuncio, normalizar_pendientes
from segundea.normalizar import ia, nucleo


def ide(titulo, desc="", **kw):
    kw.setdefault("crear_ficha", False)
    kw.setdefault("arreglos", ARREGLOS)
    return identificar(titulo + "\n" + desc, kw.pop("nicho", None), **kw)


ARREGLOS = [
    {"id": "joystick_drift", "nichos": ["consolas"], "detecta": ["drift", "joystick", "se mueve solo", "stick"], "activo": True},
    {"id": "limpieza_estetica", "nichos": ["consolas", "moviles", "lego"], "detecta": ["sucio", "polvo", "marcas"], "activo": True},
    {"id": "cargador_cable", "nichos": ["consolas", "moviles"], "detecta": ["sin cargador", "sin cable"], "activo": True},
    {"id": "lego_piezas", "nichos": ["lego"], "detecta": ["faltan piezas", "incompleto"], "activo": True},
]


# ───────────── fichas ─────────────
@pytest.mark.parametrize("titulo,clave", [
    ("PS5 Digital con 2 mandos", "consolas|sony|ps5|digital"),
    ("PlayStation 5 Slim con Lector de Discos", "consolas|sony|ps5|slim"),
    ("PS5 Slim Digital + Mando DualSense Edge", "consolas|sony|ps5|slim-digital"),
    ("Sony PlayStation 5 Pro (PS5 Pro) 2TB", "consolas|sony|ps5|pro"),
    ("Consola PlayStation 4 (PS4) 1TB con 2 mandos", "consolas|sony|ps4|normal"),
    ("PS4 Pro 1TB", "consolas|sony|ps4|pro"),
    ("Nintendo Switch OLED Blanca", "consolas|nintendo|switch|oled"),
    ("Nintendo Switch Lite Azul", "consolas|nintendo|switch|lite"),
    ("Nintendo Switch V1 (Vulnerable)", "consolas|nintendo|switch|v1"),
    ("Nintendo Switch 2 + Mario Kart World", "consolas|nintendo|switch-2|estandar"),
    ("Xbox Series S 512GB con 2 mandos", "consolas|microsoft|xbox-series-s|512gb"),
    ("XBOX Series X 1TB con lector de discos", "consolas|microsoft|xbox-series-x|estandar"),
    ("Steam Deck OLED 1TB + Dock Oficial", "consolas|valve|steam-deck|oled-1tb"),
    ("Steam Deck 64GB + Tarjeta 256GB Samsung", "consolas|valve|steam-deck|lcd-64gb"),
    ("Mando PS5 DualSense (nuevo a estrenar)", "consolas|sony|dualsense|estandar"),
    ("Mando DualSense Edge PS5", "consolas|sony|dualsense-edge|estandar"),
    ("Joystick Sony PS4 DualShock 4 Nero", "consolas|sony|dualshock-4|estandar"),
    ("Pareja de Joy-Con y Joy-Con Grip", "consolas|nintendo|joy-con|par"),
    ("Mando Pro Controller Nintendo Switch", "consolas|nintendo|pro-controller|switch"),
    ("New Nintendo 3DS XL Azul", "consolas|nintendo|3ds|new-xl"),
    ("iPhone 13 Pro 128GB Grafito", "moviles|apple|iphone-13-pro|128gb"),
    ("IPHONE 14 PRO MAX 256GB MORADO 100% BAT", "moviles|apple|iphone-14-pro-max|256gb"),
    ("iPhone 15 Plus 256GB Azul", "moviles|apple|iphone-15-plus|256gb"),
    ("iPhone 13 mini", "moviles|apple|iphone-13-mini"),
    ("SAMSUNG GALAXY S25 12/256GB SILVER SHADOW", "moviles|samsung|galaxy-s25|256gb"),
    ("Samsung Galaxy S24 Ultra 256GB Negro", "moviles|samsung|galaxy-s24-ultra|256gb"),
    ("Google Pixel 8 PRO 12/128G", "moviles|google|pixel-8-pro|128gb"),
    ("iPad 10ª generación 64GB Azul", "moviles|apple|ipad-10|64gb"),
    ("iPad Air M2 128GB (13 pulgadas)", "moviles|apple|ipad-air-m2-13|128gb"),
    ("iPad Pro M4 13 512GB + Magic Keyboard", "moviles|apple|ipad-pro-m4-13|512gb"),
    ("LEGO Star Wars Carbon-Freezing Chamber 75137", "lego|75137"),
    ("Lego 3182 Aeroporto + Torre Controllo", "lego|3182"),
])
def test_fichas(titulo, clave):
    r = ide(titulo)
    assert r["clave"] == clave, r
    assert r["nombre"]
    assert "no_es_producto" not in r["problemas"]


@pytest.mark.parametrize("titulo,tax,precio", [
    ("Funda Nintendo Switch Splatoon 2", None, 10),
    ("Funda para Samsung Galaxy S24", None, 3),
    ("Cristal Templado JETech para Samsung Galaxy S26", None, 4),
    ("Gran Turismo 7 (PS4)", ["Video games"], 35),
    ("Juego ps5 Gran Turismo 7", None, 30),
    ("Pokémon Y (Nintendo 3DS)", None, 38),
    ("Caja PS5 Slim", None, 15),
    ("Pantalla iPhone 14 Pro Max soft oled", None, 63),
    ("Piezas de repuesto para iPhone 11", None, 50),
    ("Busco PS5 digital", None, 300),
    ("Google Pixel 11 pro xl cambio", None, 1080),
    ("Joycons NUEVOS compatibles con nintendo switch", None, 20),
    ("LEGO Star Wars PS4", ["Video games"], 4),
    ("Lote de piezas LEGO", None, 10),
    ("Minifigura LEGO Disney 100 Tiana", None, 7),
    ("Soporte para mando PS5 DualSense", None, 8),
    ("Xiaomi redmi 5 y Samsung s9", None, 18),
    ("Switch Gigabit Gestionable Netgear GS105E", None, 20),
])
def test_no_es_producto(titulo, tax, precio):
    r = ide(titulo, taxonomia=tax, precio=precio)
    assert r["clave"] is None, r
    if "Switch Gigabit" not in titulo:
        assert "no_es_producto" in r["problemas"], r


def test_lego_numero_en_descripcion_y_lote():
    r = ide("LEGO Harry Potter Torre de astronomia", "Set 75969 completo del año 2020", nicho="lego")
    assert r["clave"] == "lego|75969"
    r = ide("Set de 3 LEGO Botanicals", "10369, 10343 y 10368", nicho="lego")
    assert r["clave"] is None and "no_es_producto" in r["problemas"]
    r = ide("LEGO City sin número", "", nicho="lego")
    assert r["clave"] is None and "no_es_producto" not in r["problemas"]


# ───────────── grado ─────────────
@pytest.mark.parametrize("titulo,desc,condicion,grado", [
    ("Nintendo Switch OLED", "", "as_good_as_new", "A"),
    ("Nintendo Switch OLED", "", "good", "B"),
    ("Nintendo Switch OLED", "", "fair", "C"),
    ("Nintendo Switch OLED", "", "has_given_it_all", "D"),
    ("Nintendo Switch OLED", "Precintada, sin abrir", "good", "A"),
    ("Nintendo Switch OLED", "Tiene varios rayones en la pantalla", "as_good_as_new", "C"),
    ("Nintendo Switch OLED", "Sin golpes ni arañazos, como nueva", None, "A"),
    ("Nintendo Switch OLED", "Funciona perfectamente. Tiene un golpe en la esquina", None, "C"),
    ("Nintendo Switch OLED", "Pequeñas marcas de uso", None, "B"),
    ("Mando PS5 DualSense", "Tiene un poco de drift en el izquierdo", None, "D"),
    ("Mando PS5 DualSense", "No tiene drift, va perfecto", None, "B"),
    ("iPhone 13 128GB", "", None, "B"),
])
def test_grado(titulo, desc, condicion, grado):
    r = ide(titulo, desc, condicion=condicion)
    assert r["grado"] == grado, r


def test_grado_supuesto_baja_confianza():
    a, b = ide("iPhone 13 128GB"), ide("iPhone 13 128GB", "en buen estado")
    assert a["grado_origen"] == "supuesto" and b["grado_origen"] == "texto"
    assert a["conf"] < b["conf"]


# ───────────── problemas ─────────────
@pytest.mark.parametrize("desc,problema", [
    ("No enciende, se queda en el logo", "no_enciende"),
    ("Se vende para piezas", "para_piezas"),
    ("La pantalla está rota pero funciona", "pantalla_rota"),
    ("Bloqueado por iCloud", "icloud"),
    ("Se me cayó al agua", "mojado"),
    ("Está sin probar, era de mi hermano", "sin_probar"),
    ("El Face ID no funciona", "averia"),
])
def test_problemas(desc, problema):
    r = ide("iPhone 13 128GB", desc)
    assert problema in r["problemas"], r


@pytest.mark.parametrize("desc", [
    "Libre de iCloud y restaurado de fábrica", "Sin golpes, pantalla perfecta", "Protector de pantalla roto, la pantalla perfecta",
    "Precintado, sin probar", "Si no enciende te devuelvo el dinero", "Sin cuenta de iCloud: listo para usar",
])
def test_problemas_negados(desc):
    r = ide("iPhone 13 128GB", desc)
    assert r["problemas"] == [], r


# ───────────── extras y arreglos ─────────────
def test_extras_consola():
    r = ide("PlayStation 5 Slim 1TB + 2 Mandos + 3 Juegos", "Con caja original y factura. Garantía hasta marzo de 2027.")
    e = r["extras"]
    assert e["mandos"] == 2 and e["juegos"] == 3 and e["caja"] is True and e["factura"] is True
    assert e["garantia"] is True and e["garantia_hasta"] == "2027"


def test_extras_movil():
    r = ide("IPHONE 13 PRO 256GB AZUL 100% BAT - 0 CICLOS", "Sin caja. Incluye funda y cargador")
    e = r["extras"]
    assert e["bateria"] == 100 and e["ciclos"] == 0 and e["almacenamiento_gb"] == 256 and e["caja"] is False
    assert "funda" in e["accesorios"] and "cargador" in e["accesorios"]
    assert r["grado"] == "A"


def test_extras_lego():
    r = ide("LEGO Technic 42115 Lamborghini", "Montado una vez, completo con instrucciones y caja", nicho="lego")
    e = r["extras"]
    assert e["instrucciones"] and e["completo"] and e["caja"] and e["montado"]


def test_arreglos():
    assert ide("Mando PS5 DualSense", "tiene drift en el stick izquierdo")["arreglable"] == ["joystick_drift"]
    assert ide("Mando PS5 DualSense", "sin drift, joysticks en perfecto estado")["arreglable"] == []
    assert ide("Mando PS5 TMR", "Mando con joystick anti-drift")["arreglable"] == []
    assert ide("iPhone 13 128GB", "Se vende sin cargador")["arreglable"] == ["cargador_cable"]
    assert "lego_piezas" in ide("LEGO City 60111", "Le faltan piezas", nicho="lego")["arreglable"]


def test_identificar_formato_contrato():
    r = ide("ps5 digital con 2 mandos")
    for k in ("ficha_id", "clave", "nombre", "nicho", "grado", "extras", "problemas", "conf"):
        assert k in r
    assert 0 <= r["conf"] <= 1


# ───────────── base de datos ─────────────
def _anuncio_prueba(c, item, titulo, desc, condicion=None, precio=300):
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, descripcion, precio, precio_inicial, condicion, raw)
                 values (%s,'wallapop',%s,'consolas',%s,%s,%s,%s,%s,'{}'::jsonb)
                 on conflict (id) do update set titulo=excluded.titulo, descripcion=excluded.descripcion,
                        condicion=excluded.condicion, normalizado_en=null""",
              (f"wallapop:{item}", item, titulo, desc, precio, precio, condicion))


@pytest.fixture
def bd():
    from segundea.db import conn
    with conn() as c:
        _anuncio_prueba(c, "test-norm-1", "PS5 Digital + 2 mandos", "Como nueva, con caja", "good")
    yield conn
    with conn() as c:
        c.execute("delete from anuncios where id like 'wallapop:test-norm-%'")


def test_normalizar_anuncio_escribe(bd):
    r = normalizar_anuncio("wallapop:test-norm-1")
    with bd() as c:
        a = c.execute("""select a.*, f.clave from anuncios a join fichas f on f.id=a.ficha_id
                         where a.id='wallapop:test-norm-1'""").fetchone()
    assert a["clave"] == "consolas|sony|ps5|digital" == r["clave"]
    assert a["grado"] == "B" and a["extras"]["mandos"] == 2 and a["normalizado_por"] == "reglas"
    assert a["normalizado_en"] is not None and a["norm_version"] == nucleo.VERSION


def test_trigger_renormaliza_al_cambiar(bd):
    normalizar_anuncio("wallapop:test-norm-1")
    with bd() as c:
        c.execute("update anuncios set precio=280 where id='wallapop:test-norm-1'")
        assert c.execute("select normalizado_en from anuncios where id='wallapop:test-norm-1'").fetchone()["normalizado_en"]
        c.execute("update anuncios set condicion='fair' where id='wallapop:test-norm-1'")
        assert c.execute("select normalizado_en from anuncios where id='wallapop:test-norm-1'").fetchone()["normalizado_en"] is None
    assert normalizar_pendientes(5000) >= 1
    with bd() as c:
        assert c.execute("select grado from anuncios where id='wallapop:test-norm-1'").fetchone()["grado"] == "C"


# ───────────── IA (cliente simulado; sin clave real) ─────────────
class ClienteFalso:
    def __init__(self, respuesta: dict | None, stop="end_turn"):
        self.respuesta, self.stop, self.peticiones = respuesta, stop, []
        self.messages = self

    def create(self, **kw):
        self.peticiones.append(kw)
        texto = json.dumps(self.respuesta) if self.respuesta is not None else ""
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=texto)])


ANUNCIO_DUDOSO = {"id": "wallapop:test-norm-ia", "titulo": "Consola portátil buen estado", "descripcion": "La OLED de Nintendo, 64GB",
                  "precio": 220, "condicion": None, "nicho": "consolas", "tax": []}


def test_ia_desactivada_por_defecto(monkeypatch):
    monkeypatch.setattr(ia.config, "ANTHROPIC_API_KEY", "")
    assert ia.disponible() is False


def test_ia_mejora_dudoso():
    reglas = ide(ANUNCIO_DUDOSO["titulo"], ANUNCIO_DUDOSO["descripcion"])
    assert reglas["conf"] < nucleo.UMBRAL_DUDOSO
    cli = ClienteFalso({"es_producto": True, "nicho": "consolas", "marca": "nintendo", "modelo": "switch", "variante": "oled",
                        "nombre": "Nintendo Switch OLED", "grado": "B", "problemas": [],
                        "extras": {"mandos": None, "juegos": None, "caja": True, "bateria": None, "almacenamiento_gb": 64,
                                   "factura": None, "garantia": None}, "confianza": 0.8})
    r = ia.revisar(ANUNCIO_DUDOSO, reglas, cliente=cli)
    assert r["clave"] == "consolas|nintendo|switch|oled" and r["ficha_id"]
    assert r["normalizado_por"] == "haiku" and r["extras"]["caja"] is True and r["grado"] == "B"
    pet = cli.peticiones[0]
    assert pet["model"] == ia.config.MODELO_LECTOR
    assert pet["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in pet and "thinking" not in pet


def test_ia_respuesta_invalida_o_rechazo_se_ignora():
    reglas = ide(ANUNCIO_DUDOSO["titulo"], ANUNCIO_DUDOSO["descripcion"])
    assert ia.revisar(ANUNCIO_DUDOSO, reglas, cliente=ClienteFalso({"es_producto": True, "nicho": "lego", "marca": "lego",
                                                                    "modelo": "abc", "variante": None, "nombre": "x",
                                                                    "grado": None, "problemas": [], "extras": {},
                                                                    "confianza": 1})) is None
    assert ia.revisar(ANUNCIO_DUDOSO, reglas, cliente=ClienteFalso(None, stop="refusal")) is None


def test_ia_no_es_producto():
    reglas = ide(ANUNCIO_DUDOSO["titulo"], ANUNCIO_DUDOSO["descripcion"])
    cli = ClienteFalso({"es_producto": False, "nicho": "otro", "marca": None, "modelo": None, "variante": None, "nombre": None,
                        "grado": None, "problemas": ["no_es_producto"],
                        "extras": {"mandos": None, "juegos": None, "caja": None, "bateria": None, "almacenamiento_gb": None,
                                   "factura": None, "garantia": None}, "confianza": 0.9})
    r = ia.revisar(ANUNCIO_DUDOSO, reglas, cliente=cli)
    assert r["ficha_id"] is None and r["problemas"] == ["no_es_producto"]


# ───────────── v2: recambios/accesorios sueltos y precio incoherente ─────────────
@pytest.mark.parametrize("titulo,desc,precio", [
    ("🇪🇸Pack Xbox Series X", "Dos videojuegos para Xbox Series X: Hogwarts Legacy y Gotham Knights.", 24.9),
    ("Batteria iphone 13 originale nuova", "Batteria iphone 13 originale apple nuova", 30),
    ("iPhone 13 batería original nueva", "", 25),
    ("NUEVO A ESTRENAR. Nintendo Switch 2 Pokémon Gengar", "Mando con cable para Nintendo Switch, con diseño temático", 35),
    ("PS5 Slim carcasa blanca", "", 20),
    ("iPhone 14 Pro tapa trasera", "", 15),
    ("Xbox Series X mando", "", 30),
])
def test_piezas_y_accesorios_sueltos(titulo, desc, precio):
    r = ide(titulo, desc, precio=precio)
    assert r["clave"] is None and "no_es_producto" in r["problemas"], r


@pytest.mark.parametrize("titulo,precio", [
    ("iPhone 13 pantalla rota", 80), ("iPhone 13 batería 85%", 110), ("Xbox Series X con mando", 150),
    ("PS5 + mando", 300), ("Mando para Xbox Series X", 30),
])
def test_producto_barato_no_es_accesorio(titulo, precio):
    assert ide(titulo, precio=precio)["clave"] is not None


def test_precio_incoherente_marca_sin_descartar():
    r = ide("Xbox Series S Blanca", "Consola Xbox Series S", precio=1)
    nucleo.marcar_precio(r, 1, None, r["producto"].suelo)
    assert r["clave"] and "precio_incoherente" in r["problemas"] and r["conf"] <= 0.45
    r = ide("Nintendo Switch OLED", "", precio=40)
    nucleo.marcar_precio(r, 40, 200, r["producto"].suelo)          # 40 < 25 % de 200
    assert "precio_incoherente" in r["problemas"]
    r = ide("Nintendo Switch OLED", "", precio=120)
    nucleo.marcar_precio(r, 120, 200, r["producto"].suelo)
    assert "precio_incoherente" not in r["problemas"]


@pytest.mark.parametrize("titulo,clave", [
    ("Mandos Joy-Con Nintendo Switch", "consolas|nintendo|joy-con|par"),
    ("Mando Joy-Con izquierdo Nintendo Switch Azul", "consolas|nintendo|joy-con|suelto"),
    ("Iphone 13 (Para piezas)", "moviles|apple|iphone-13"),
])
def test_v2_no_rompe_productos(titulo, clave):
    assert ide(titulo, precio=30)["clave"] == clave


# ───────────── v3: accesorios en otros idiomas, averías multi-idioma y solo España ─────────────
@pytest.mark.parametrize("titulo,desc,precio,clave", [
    # portugués: «comando» = mando → es el mando, no la consola
    ("Comando PS4 Original Sunset Orange", "Comando original para PlayStation 4 na cor Sunset Orange. Na caixa.", 24.99,
     "consolas|sony|dualshock-4|estandar"),
    ("Comando PS5 (PlayStation 5) Azul", "", 30, "consolas|sony|dualsense|estandar"),
    ("Comando Nintendo Switch Pro Zelda", "", 60, "consolas|nintendo|pro-controller|switch"),
    ("Manette PS4 noire officielle", "", 25, "consolas|sony|dualshock-4|estandar"),
    ("Controller Nero PS4 PlayStation 4 Originale", "", 23.9, "consolas|sony|dualshock-4|estandar"),
])
def test_mando_en_otros_idiomas_es_mando(titulo, desc, precio, clave):
    r = ide(titulo, desc, precio=precio)
    assert r["clave"] == clave and "no_es_producto" not in r["problemas"], r


@pytest.mark.parametrize("titulo,desc,precio,tax", [
    ("Astro A50 X inalámbricos PS5 Xbox PC + base",
     "Vendo auriculares gaming Logitech G ASTRO A50 X negros con estación base de carga.", 240, ["Gaming headsets"]),
    ("Astro A50 X inalámbricos PS5 Xbox PC + base", "", 240, None),
    ("auricular ps5 pdp airlite pro", "", 15, None),
    ("PS5 auriculares inalámbricos Pulse 3D", "", 60, None),
    ("Cuffie wireless per PS5", "", 40, None),
    ("Auscultadores PS4 sem fio", "", 20, None),
    ("Headset gaming PS5", "", 30, None),
    ("Casque PS5 Pulse Elite", "", 90, None),
    ("iPhone 15 Pro funda MagSafe", "", 20, None),
    ("Volante Logitech G29 PS5", "", 150, None),
    ("Estojo Protetor Original Steam Deck", "", 10, None),
    ("Piedini di ricambio per PS5 Slim Digital", "", 2, None),
    ("Tastiera Logitech Combo Touch per iPad Air 13", "", 80, None),
    ("60W Nintendo Switch, Lite y OLED", "", 20, None),
    ("PS5 850GB SCAMBIO CON XBOX SERIE X", "", 500, None),
    ("Mando PS5 Sony SCUF Gaming Negro", "", 115, None),
    ("Mando Nacon para PlayStation 4", "", 25, None),
    ("Nintendo Switch OLED cargador", "", 15, ["Accessories & spare parts for consoles"]),
])
def test_accesorios_no_son_el_producto(titulo, desc, precio, tax):
    r = ide(titulo, desc, precio=precio, taxonomia=tax)
    assert r["clave"] is None and "no_es_producto" in r["problemas"], r


@pytest.mark.parametrize("titulo,clave,extras", [
    ("PS5 con 2 mandos", "consolas|sony|ps5|estandar", {"mandos": 2}),
    ("PlayStation 5 Slim 1TB con 2 mandos", "consolas|sony|ps5|slim", {"mandos": 2}),
    ("PS5 Slim + auriculares Pulse 3D", "consolas|sony|ps5|slim", {}),
    ("Nintendo Switch OLED con funda y cargador", "consolas|nintendo|switch|oled", {}),
    ("iPhone 13 128GB funda", "moviles|apple|iphone-13|128gb", {}),
    ("Consola PS4 Slim auriculares de regalo", "consolas|sony|ps4|slim", {}),
    ("PS4 Pro 1TB 2 mandos", "consolas|sony|ps4|pro", {"mandos": 2}),
])
def test_consola_con_extras_sigue_siendo_consola(titulo, clave, extras):
    r = ide(titulo, precio=250, taxonomia=["Consoles"] if "iphone" not in titulo.lower() else ["Smartphones"])
    assert r["clave"] == clave and "no_es_producto" not in r["problemas"], r
    for k, v in extras.items():
        assert r["extras"].get(k) == v, r


@pytest.mark.parametrize("titulo,desc,problema", [
    ("Nintendo Switch OLED + Joycons", "- Versão Ecrã OLED\n- Botões R e ZL dos Joycons não estão a funcionar\n"
     "- Apenas Nintendo Switch e Joycons, sem dock e sem cabos", "averia"),
    ("iPhone 15 128GB Blu", "- Doppia fotocamera posteriore. Funziona tutto tranne altoparlante in basso funziona anche "
     "con viva voce", "averia"),
    ("PS4 Slim (PlayStation 4)", "Le falta disco duro y la tapa del disco duro y el muelle del lector funciona "
     "perfectamente la consola", "averia"),
    ("Nintendo Switch OLED Pantalla", "Consola Nintendo Switch OLED\n- Únicamente requiere limpieza de ventilador y "
     "cambio de raíles para joycons (Sí se conectan inalámbricamente)", "averia"),
    ("PS4 Slim", "Vendo PS4 sin disco duro", "averia"),
    ("PS4 Pro", "Manca l'hard disk, per il resto funziona", "averia"),
    ("Xbox Series S", "Los botones no funcionan", "averia"),
    ("iPhone 13", "Funciona todo menos el Face ID", "averia"),
    ("iPhone 12", "Everything works except the speaker", "averia"),
    ("iPhone 12", "Tout fonctionne sauf le micro", "averia"),
    ("Switch Lite", "Console da riparare", "para_piezas"),
])
def test_averias_multi_idioma(titulo, desc, problema):
    assert problema in ide(titulo, desc)["problemas"]


@pytest.mark.parametrize("titulo,desc", [
    ("PS5 Digital", "PS5 edición digital (sin lector de discos), funciona perfectamente"),
    ("PS4 Slim", "No le falta nada, con disco duro de 1TB"),
    ("iPhone 13", "Funciona perfectamente salvo un pequeño rayón en la trasera"),
    ("iPhone 13 Pro", "En perfecto estado y funciona perfectamente. Necesita cambio de batería"),
    ("iPhone 14", "Non è rotto, funziona tutto"),
    ("Switch OLED", "Sem riscos, não está estragada"),
    ("PS5 Slim", "No necesita ninguna reparación, todo perfecto"),
    ("Xbox Series X", "Si necesitas cambiar algo me dices"),
])
def test_averias_sin_falsos_positivos(titulo, desc):
    r = ide(titulo, desc)
    assert not {"averia", "para_piezas"} & set(r["problemas"]), r


def test_solo_espana():
    assert nucleo.fuera_de_espana("PT") and nucleo.fuera_de_espana("it") and nucleo.fuera_de_espana("AD")
    assert not nucleo.fuera_de_espana("ES") and not nucleo.fuera_de_espana(None)
    assert nucleo.fuera_de_espana(None, "4405-956")                # código postal portugués
    assert not nucleo.fuera_de_espana(None, "08001")
    r = ide("PS5 Slim 1TB con 2 mandos", "", pais="PT", cp="4405-956")
    assert r["clave"] == "consolas|sony|ps5|slim" and "fuera_de_espana" in r["problemas"]
    assert "fuera_de_espana" not in ide("PS5 Slim 1TB con 2 mandos", "", pais="ES")["problemas"]


def test_normalizar_anuncio_fuera_de_espana(bd):
    from segundea.db import conn
    aid = "wallapop:tstnorm_pais"
    with conn() as c:
        c.execute("delete from anuncios where id=%s", (aid,))
        c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, descripcion, precio, precio_inicial, cp, raw)
                     values (%s,'wallapop','tstnorm_pais','consolas','Nintendo Switch OLED','Como nueva',150,150,'80141',
                             '{"location": {"country_code": "IT", "city": "Secondigliano"}}'::jsonb)""", (aid,))
    try:
        r = normalizar_anuncio(aid)
        assert "fuera_de_espana" in r["problemas"]
    finally:
        with conn() as c:
            c.execute("delete from anuncios where id=%s", (aid,))


# ───────────── auditoría de precios 12/11: variante en la descripción, Portal, Lego, cebos ─────────────
@pytest.mark.parametrize("titulo,desc,modelo,clave", [
    ("Consola PlayStation 5 (PS5)", "PlayStation 5 Digital Edition, 825GB, muy poco uso", None, "consolas|sony|ps5|digital"),
    ("Consola PlayStation 5 (PS5)", "Vendo mi PS5 Slim Digital de 1TB en perfecto estado", None, "consolas|sony|ps5|slim-digital"),
    ("PS5 Slim (PlayStation 5) 825GB", "Digital edition, con su mando", None, "consolas|sony|ps5|slim-digital"),
    ("E594300-0 CONSOLA PS5 SONY PLAYSTATION 5 SLIM DIGI", "", None, "consolas|sony|ps5|slim-digital"),
    ("Consola PlayStation 5 (PS5)", "Consola en buen estado", "PlayStation 5 Slim Digital", "consolas|sony|ps5|slim-digital"),
    ("Consola PlayStation 5 (PS5) Fortnite", "PlayStation 5 Slim con lector, 1TB", None, "consolas|sony|ps5|slim"),
    # lo que NO debe cambiar
    ("PS5 con lector", "Incluye acceso a biblioteca digital y juegos digitales", None, "consolas|sony|ps5|estandar"),
    ("Consola PlayStation 5 (PS5)", "Con lector de discos. Factura de Zona Digital Figueres", None, "consolas|sony|ps5|estandar"),
    ("Playstation 5 fat con lector", "La vendo porque me he comprado la PS5 Pro", None, "consolas|sony|ps5|estandar"),
    ("PS5 Pro 2TB", "Es digital, sin lector", None, "consolas|sony|ps5|pro"),
    ("Xbox Series X Blanca", "Consola Xbox Series X en su edición digital de color blanco", None,
     "consolas|microsoft|xbox-series-x|digital"),
])
def test_variante_de_la_descripcion(titulo, desc, modelo, clave):
    assert ide(titulo, desc, precio=400, modelo_wallapop=modelo)["clave"] == clave


def test_modelo_wallapop_de_caracteristicas():
    assert nucleo._modelo_wallapop("In its box · Sony · PlayStation 5 Digital Edition · White") == "PlayStation 5 Digital Edition"
    assert nucleo._modelo_wallapop(None) is None and nucleo._modelo_wallapop("Good") is None


def test_ps5_portal_no_es_ps5():
    assert ide("Consola PS5 Portal", "Mando remote player", precio=160)["clave"] is None


@pytest.mark.parametrize("titulo,desc", [
    ("Minifigura LEGO Polka-Dot Man (sh0397)", ""),
    ("Harry Potter LEGO: 1001 pegatinas", ""),
    ("LEGO Ideas 21330 Solo en Casa - Módulo Cocina", ""),
    ("LEGO 11390 Minifigure Goku + Nuvola Speedy", ""),
    ("juego de construccion lego star wars yoda", "Ref. 267869 en muy buen estado"),
])
def test_lego_no_set(titulo, desc):
    assert ide(titulo, desc, precio=20)["clave"] is None


def test_lego_set_normal_sigue():
    assert ide("LEGO Ideas Solo en Casa (21330)", "", precio=200)["clave"] == "lego|21330"
    assert ide("LEGO Icons Shenron & Goku Dragon Ball 11390", "", precio=120)["clave"] == "lego|11390"


def test_precio_incoherente_aunque_la_mediana_este_contaminada():
    """Galaxy S23 «a 70 €» con la mediana de su ficha ya en 71 € por los propios cebos: el suelo del catálogo manda."""
    r = ide("Samsung Galaxy S23", "Smartphone Samsung Galaxy S23", precio=70)
    nucleo.marcar_precio(r, 70, 71, r["producto"].suelo)
    assert "precio_incoherente" in r["problemas"]


# ───────────── auditoría de las 85 oportunidades visibles (12/11): textos reales ─────────────
def test_version_reglas():
    assert nucleo.VERSION >= 5


@pytest.mark.parametrize("anuncio,titulo,desc,condicion,problema", [
    # 1. la negación «sin marcas de uso» ya no llega hasta «el face id no va» (salía grado A)
    ("ejkmg87rvpzx", "iPhone 15 Plus , mas modelos en mi perfil",
     "Iphone 15 plus de 128g , bateria al 84% , pantalla cambiada por una igual q la original esta a estrenar sin "
     "marcas de uso , el face id no va por ende tampoco la cámara frontal, tiene pequeños detalles en los bordes q no "
     "se notan con protector , con funda de regalo y cable de carga", "good", "averia"),
    ("mzn3r2k84yjn", "Nintendo Switch 2",
     "Nintendo Switch 2 en venta – Con problema de conexión de los Joy-Con 2\n\nVendo Nintendo Switch 2.\n\nLa consola "
     "se ha restablecido de fábrica, pero se queda bloqueada en la configuración inicial, en la pantalla donde solicita "
     "conectar los Joy-Con 2.\n\nLos mandos Joy-Con 2 son originales. Al colocarlos en la consola, se encienden las "
     "luces, pero no responden ni permiten completar la configuración.\n\nNo sé exactamente cuál es el problema ni si "
     "necesita reparación.\n\nSe vende tal como está", "as_good_as_new", "averia"),
    ("w67vm4l5n86x", "iPhone 13 Pro Max 128GB Dorado",
     "Ref. 263252. 82% Batería. Pantalla con fracturas, se ha puesto un protector.de pantalla.", None, "pantalla_rota"),
    ("v6gpd0p87l6e", "Nintendo 3DS Azul",
     "Consola portátil Nintendo 3DS en color azul aqua, con un diseño compacto y estilizado. Funciona bien, pero la "
     "pantalla superior si la mueves mucho, se va algunas veces.", None, "averia"),
    ("pzpkl2ry24j3", "Samsung Galaxy S21 5G",
     "Móvil Samsung Galaxy S21 5G 128g en color negro, con un diseño estilizado y compacto.\nEl teléfono está bien la "
     "pantalla esta bien y funciona perfectamente lo único que tiene es en la esquina una mancha negra pequeña que "
     "apenas se nota pero no afecta a su función", None, "averia"),
    ("x6qq5moxxe6y", "iPhone 13 Pro 256GB",
     "Batería 90% cambiada por una compatible, entrego original que marcaba 70, oscilación en la imagen al  usar la "
     "cámara con el zoom al máximo,  entrego con funda y cristal templado", None, "averia"),
    ("w67vm4legw6x", "iPhone 17 Pro Max 256GB Plata",
     "Telefono en perfecto funcionamiento, algún desperfecto en carcasa, y un punto en pantalla, pantalla intacta, el "
     "punto no aumenta el tamaño ni afecta en la visibilidad del teléfono.", None, "averia"),
    ("ejkmgxmwxpzx", "iPhone 13 Blanco",
     "Salud de bateria 87%, la pantalla fue cambiada por otra que no es original, cuenta con un fallo en la placa base "
     "que hay que reparar", None, "averia"),
    # 3. tiendas
    ("9jdwok0m3d6k", "iPhone 18 Pro Max", "iPhone 18 Pro Max en  color Burdeos  con acabado mate.\n\nTenemos azul  y "
     "negro también \nSomos tiend\n- Módulo de cámaras trasero con tres lentes.", "un_opened", "tienda"),
    ("w67vm4l5n86x-tienda", "iPhone 13 Pro Max 128GB Dorado",
     "Ref. 263252. 82% Batería.\nTodos nuestros productos tienen garantía hasta de un año. Estamos abiertos de lunes a "
     "viernes de 10:00 a 14:00. Si tienes alguna duda no dudes en llamarnos al 916396346 . Plaza Cristóbal Colón 2, "
     "Majadahonda. Hacemos envíos.", None, "tienda"),
])
def test_auditoria_problemas(anuncio, titulo, desc, condicion, problema):
    r = ide(titulo, desc, precio=300, condicion=condicion)
    assert problema in r["problemas"], (anuncio, r["problemas"])


@pytest.mark.parametrize("texto", [
    "iPhone 13 sin golpes, rayas ni marcas, funciona todo",
    "Switch OLED sin golpes ni arañazos, como nueva",
    "PS5 perfecta. La pantalla no tiene manchas ni puntos muertos",
    "iPhone 14, nunca se ha cambiado la pantalla ni la batería, todo original",
    "iPad Pro (las manchas negras son para ocultar mis datos)",
    "Steam Deck, si no funciona algo te devuelvo el dinero",
    "Nintendo Switch Lite. Joysticks arreglados por Nintendo, por lo que no tiene el defecto de fábrica del drift.",
])
def test_auditoria_sin_falsos_positivos(texto):
    r = ide(texto.split(",")[0].split(".")[0], texto, precio=300)
    assert not {"averia", "pantalla_rota", "tienda"} & set(r["problemas"]), r["problemas"]


def test_negacion_solo_lo_que_niega():
    from segundea.normalizar.texto import limpiar, negado
    t = limpiar("sin marcas de uso , el face id no va")
    assert not negado(t, t.index("face id"))
    t = limpiar("sin golpes, rayas ni marcas")
    assert negado(t, t.index("rayas"))                      # lista negada tras la coma: sigue negada
    t = limpiar("sin golpes, pequeñas rayas en la trasera")
    assert not negado(t, t.index("rayas"))


@pytest.mark.parametrize("anuncio,titulo,desc,condicion,maximo", [
    # 2. pieza sustituida no original ⇒ como mucho C; batería mala ⇒ C; batería < 80 % ⇒ B
    ("ejkmg80n2pzx", "iPhone 15 Pro 256GB 100%", "📱 iPhone 15 Pro – 256 GB\n✨ Estado: Impecable\n🔋 Salud de batería: 100%\n"
     "🔄 Ciclos de batería: 0\n🔧 Pantalla y batería sustituidas\n✅ Estado estético perfecto", None, "C"),
    ("x6qq5moxxe6y", "iPhone 13 Pro 256GB", "Batería 90% cambiada por una compatible, entrego original que marcaba 70",
     None, "C"),
    ("x6qq5mg2ne6y", "iPhone 12 128GB", "iPhone 12 con un diseño estilizado y compacto.\n\n- 128GB de capacidad de "
     "almacenamiento.\nSe vende a ese precio por la salud de la batería que perfectamente dura 2 dias", "as_good_as_new", "C"),
    ("bateria-76", "iPhone 13 Blanco", "Perfecto estado.\n- Salud de la batería 76%.", "as_good_as_new", "B"),
])
def test_auditoria_tope_de_grado(anuncio, titulo, desc, condicion, maximo):
    r = ide(titulo, desc, precio=300, condicion=condicion)
    assert "ABCD".index(r["grado"]) >= "ABCD".index(maximo), (anuncio, r["grado"])


def test_pieza_original_no_baja_grado():
    r = ide("iPhone 14 Pro 256GB", "Impecable. Batería original recién cambiada en Apple al 100%", precio=500,
            condicion="as_good_as_new")
    assert r["grado"] == "A"


@pytest.mark.parametrize("anuncio,titulo,desc", [
    # 3. servicio y «solo cambio» en la descripción
    ("x6qq5m81lq6y", "Limpieza y pasta térmica PS4", "¿Tu PS4 hace mucho ruido? Necesita limpieza.\n\nPrecio: 30 € de "
     "mano de obra. La pieza se presupuesta aparte según modelo y calidad, y te damos presupuesto cerrado antes de empezar."),
    ("36e531m57q6d", "PlayStation 5 pro", " CAMBIO Consolola ps5 pro con lector de disco, como nueva. SOLO ME INTERESA \n"
     "CAMBIO POR PORTATIL MINIMO RTX 5060\n750 euros no negociable"),
])
def test_auditoria_no_es_venta(anuncio, titulo, desc):
    r = ide(titulo, desc, precio=300)
    assert r["clave"] is None and "no_es_producto" in r["problemas"], anuncio


def test_no_se_vende_con_caja_si_es_venta():
    assert ide("Nintendo Switch OLED", "Impoluta. Caja no incluida, no se vende con la caja", precio=200)["clave"]


def test_auditoria_switch_sin_mandos_marca_incompleto():
    r = ide("nintendo switch oled", "la switch tiene marcas de uso necesita unos mandos la switch va formateada ya es solo "
            "comprarle mandos y jugar esta un poco sucia ya de ahi su precio", precio=150)
    assert r["clave"] == "consolas|nintendo|switch|oled" and "incompleto" in r["problemas"]
    assert r["extras"]["mandos"] == 0 and "averia" not in r["problemas"]
    assert "incompleto" not in ide("Nintendo Switch OLED", "Con sus dos joy-con y el dock", precio=200)["problemas"]


def test_auditoria_iphone_17_air():
    assert ide("iPhone 17 Air Negro", "", precio=700)["clave"].startswith("moviles|apple|iphone-air")
    assert ide("iPhone 17 Pro 256GB", "", precio=900)["clave"] == "moviles|apple|iphone-17-pro|256gb"


def test_auditoria_switch_generica():
    r = ide("Nintendo Switch", "Consola con dos mandos y dock", precio=150)
    assert r["clave"] == "consolas|nintendo|switch|generica"
    assert ide("Nintendo Switch V2", "", precio=150)["clave"] == "consolas|nintendo|switch|v2"
    assert ide("Nintendo Switch", "Es la versión con batería mejorada", precio=150)["clave"] == "consolas|nintendo|switch|v2"
    assert ide("Nintendo Switch 2017", "", precio=150)["clave"] == "consolas|nintendo|switch|v1"


def test_galaxy_mas_fundas_no_es_plus():
    assert ide("Samsung Galaxy S24 + 2 fundas", "", precio=400)["clave"].startswith("moviles|samsung|galaxy-s24")
    assert "plus" not in ide("Samsung Galaxy S24 + 2 fundas", "", precio=400)["clave"]
    assert ide("Samsung Galaxy S25+ 12/256Gb", "", precio=600)["clave"] == "moviles|samsung|galaxy-s25-plus|256gb"


@pytest.mark.parametrize("anuncio,titulo,desc", [
    # 8. título y descripción de modelos distintos
    ("v6gpd0e17l6e", "Google Pixel 8a Negro", "Móvil Google Pixel 7a en color negro, con un diseño estilizado y compacto."),
    ("4z48weloyljy", "iPhone 15 Pro 512GB 100%", "📱 iPhone 15 – 512 GB\n\n🖤 Color: Negro\n✨ Estado: Muy bueno"),
])
def test_auditoria_modelo_dudoso(anuncio, titulo, desc):
    r = ide(titulo, desc, precio=300)
    assert "modelo_dudoso" in r["problemas"] and r["conf"] <= 0.5, anuncio


@pytest.mark.parametrize("titulo,desc", [
    ("iPhone 15 Pro 256GB", "iPhone 15 Pro en perfecto estado. Incluyo funda para iPhone 15"),
    ("iPhone 14 Pro", "Vendo porque me he comprado el iPhone 16 Pro. Batería 88%"),
    ("Google Pixel 8a", "Google Pixel 8a negro, como nuevo"),
    ("IPHONE 14 128GB NEGRO", "Horario de lunes a sábado. Compramos tu móvil iPhone o Android. Financiación a 12 meses"),
])
def test_modelo_dudoso_sin_falsos_positivos(titulo, desc):
    assert "modelo_dudoso" not in ide(titulo, desc, precio=300)["problemas"]


# ───────────── 13/11: «fiables» de Valencia que se colaban ─────────────
@pytest.mark.parametrize("texto,condicion,problema,tope", [
    ("iPhone 17 en perfecto estado pantalla nueva bateria 95% - doble cámara trasera. - sin face", "good", "averia", "C"),
    ("iPhone 15 Pro. - Cristal trasero con una pequeña rotura en la esquina inferior derecha. -Pantalla levantada CON SU CAJA",
     "fair", "averia", "D"),
    ("Estado: Impecable. Salud de batería: 88%. Todo original excepto la pantalla", "as_good_as_new", None, "C"),
])
def test_valencia_13nov(texto, condicion, problema, tope):
    from segundea.normalizar.estado import grado, problemas
    from segundea.normalizar.texto import limpiar
    x = limpiar(texto)
    p = problemas(x, False)
    assert (problema in p) if problema else p == []
    assert grado(x, condicion)[0] == tope


def test_valencia_13nov_sanos_no_cambian():
    from segundea.normalizar.estado import grado, problemas
    from segundea.normalizar.texto import limpiar
    for t, c, g in [("Vendo mi movil como nuevo, todas sus piezas son sus piezas originales, no ha sido reparado", "as_good_as_new", "A"),
                    ("iPhone 13 perfecto, con funda y protector de pantalla nuevo", "as_good_as_new", "A"),
                    ("iPhone 12 con face id perfecto, sin rayas ni golpes", "good", "B")]:
        x = limpiar(t)
        assert problemas(x, False) == [] and grado(x, c)[0] == g


# ───────────── 13/11 (2.ª revisión de los 39 «fiables»): textos reales ─────────────
def _probs_tope(texto, condicion="good"):
    from segundea.normalizar.estado import grado, problemas
    from segundea.normalizar.texto import limpiar
    x = limpiar(texto)
    return problemas(x, False), grado(x, condicion)[0]


@pytest.mark.parametrize("texto,condicion,problema,grado_esperado", [
    # wzvgwgym9qzl: «roturas» (plural) y el delantero también
    ("iPhone 13 Negro\niPhone 13 en color negro.\n\n- Cristal trasero con roturas visibles y delantero es lo unico por lo "
     "demas todo funciona correctamente.\n86% de bateria", "fair", "cristal_roto", "D"),
    # 36e535xmeq6d: fisura en la pantalla, trasera agrietada y cámaras que fallan
    ("iPhone 13 Pro\niPhone 13 Pro con una fisura en la pantalla y parte trasera agrietada salud bsteria 77 camaras aveces "
     "fallan se quedan en negro precio no negociable", "good", "pantalla_rota", "D"),
    ("iPhone 13 Pro\ncamaras aveces fallan se quedan en negro", "good", "averia", "B"),
    # 3zlmvmd9qnjx: «blocado»
    ("iPhone 15 128GB Negro\n- Salud de batería al 85%. Sin caja sin cargador blocado", "good", "icloud", "B"),
    # qzmmqe5mvxzv: tienda con plantilla de emojis
    ("Mando Microsoft Xbox Elite Series 2 Core\n:package: Enviamos en 24 Horas :mag: ¡Producto probado y verificado por "
     "nosotros! ¡AGREGANOS A FAVORITOS! Envíos gratuitos en nuestra página web. ¡Ojo! Recomendamos consultar por stock",
     "good", "tienda", "B"),
    ("iPhone 13 SOLO HOY\nREBAJA SOLO PARA HOY\niPhone 13 mini\nWHATSAPP: 600.000.000\nMás modelos en mi perfil",
     "as_good_as_new", "tienda", "A"),
    ("iPhone 17 Pro Max\niPhone 17 Pro Max para repuesto, leer bien solo para repuesto.. negociable", "good", "para_piezas",
     "B"),   # (el grado D por «para piezas» lo pone identificar)
    ("iPhone 12\nsin face id, lo demás perfecto", "good", "averia", "B"),
])
def test_fiables_13nov_casos_reales(texto, condicion, problema, grado_esperado):
    p, g = _probs_tope(texto, condicion)
    assert problema in p and g == grado_esperado, (p, g)


def test_fiables_13nov_pieza_no_original():
    from segundea.normalizar.estado import tope_grado
    from segundea.normalizar.texto import limpiar
    # nz08n4lmvv6o
    for t in ["- Incluye cable de carga.\n-Salud batería 80%\n-La pantalla no es la original",
              "no es la batería original", "Mensaje de pieza desconocida en la batería"]:
        assert tope_grado(limpiar(t)) == ("C", "pieza_no_original"), t
    assert _probs_tope("-La pantalla no es la original", "good")[1] == "C"
    for t in ["Pantalla original, batería original, nunca reparado", "la pantalla es la original de Apple"]:
        assert tope_grado(limpiar(t))[1] is None, t


@pytest.mark.parametrize("texto,condicion,grado_esperado", [
    ("Pantalla, parte trasera y cámaras impecables, sin golpes ni roturas. Face ID perfecto", "as_good_as_new", "A"),
    ("Tanto la pantalla delantera como el cristal trasero están intactos, sin golpes ni grietas.", "good", "B"),
    ("- tapa trasera en perfecto estado, sin roturas\n- la consola esta bien cuidada", "as_good_as_new", "A"),
    ("Lego 42115\n- la parte trasera de la caja esta un poco rota (se puede apreciar en la foto)", "good", "B"),
    ("presenta rayones o grietas en la pantalla pero es el cristal templado, la pantalla esta perfecta", "good", "B"),
    ("iPhone 14\nNo está bloqueado, libre de iCloud", "good", "B"),
    ("Switch OLED\nOfertas absurdas = bloqueo directo. No modificada, no tocada de software.", "as_good_as_new", "A"),
    ("Mando PS4\nideal como repuesto o para estrenar mando nuevo", "as_good_as_new", "A"),
])
def test_fiables_13nov_sin_falsos_positivos(texto, condicion, grado_esperado):
    p, g = _probs_tope(texto, condicion)
    assert p == [] and g == grado_esperado, (p, g)


def test_fiables_13nov_magic_switch_es_accesorio():
    r = ide("Magic Switch v2 con adaptador y micro sd 32gb",
            "Dispositivo Magic Switch v2 con accesorios de almacenamiento.Nuevo\n- Incluye adaptador USB con carcasa naranja.",
            precio=78)
    assert "no_es_producto" in r["problemas"]


def test_fiables_13nov_modelo_de_wallapop_y_descripcion():
    # mzn3r3w812jn: título «iPhone 13», descripción y características dicen «iPhone 13 mini»
    r = ide("iPhone 13 SOLO HOY", "REBAJA SOLO PARA HOY\niPhone 13 mini \n\nEstado como nuevo", precio=150)
    assert "modelo_dudoso" in r["problemas"]
    r = ide("iPhone 13 Azul", "iPhone 13 en color azul.", precio=150, modelo_wallapop="iPhone 13 mini")
    assert "modelo_dudoso" in r["problemas"]
    assert "modelo_dudoso" not in ide("iPhone 13 Azul", "iPhone 13 en color azul.", precio=150,
                                      modelo_wallapop="iPhone 13")["problemas"]


def test_fiables_13nov_ps5_sin_decir_lector():
    # vjreneemx4zk: «Sony PlayStation 5 (PS5)» + «Acabado en blanco y negro» ⇒ puede ser la Digital
    r = ide("Sony PlayStation 5 (PS5)", "Consola Sony PlayStation 5 con un diseño estilizado y moderno.\n- Acabado en blanco y negro.",
            precio=400, modelo_wallapop="PlayStation 5")
    assert "modelo_dudoso" in r["problemas"]
    for t, d in [("PlayStation 5 (PS5) Versión Disco", "Original sin detalles"),
                 ("PlayStation 5", "Consola PlayStation 5 en su versión con lector de discos"),
                 ("PS5 con 2 juegos", "Incluye God of War en disco y GT7 en formato físico")]:
        assert "modelo_dudoso" not in ide(t, d, precio=400)["problemas"], t


# ───────────── Red de seguridad: palabras de riesgo sin resolver ─────────────
@pytest.mark.parametrize("texto,riesgo", [
    ("- Mando J-C PAD adicional en su caja.\nNo sé si van.\nDos correas", "duda"),          # 4z48w19l3ljy
    ("camaras aveces fallan se quedan en negro", "falla"),
    ("Sin caja sin cargador blocado", "bloqueo"),
    ("Batería cambiada hace un mes, no es original", "pieza_cambiada"),
    ("la parte de atras esta rota pero funciona de maravilla", "roto"),
    ("tiene un problema en la antena de red, arreglo facil", "defecto"),
    ("movil reparado recientemente y en perfecto funcionamiento", "reparado"),
    ("el joycon izquierdo a veces se desconecta", "intermitente"),
    ("se abrio para limpiar el ventilador", "manipulado"),
])
def test_red_de_seguridad_detecta(texto, riesgo):
    from segundea.normalizar.estado import riesgos_sin_resolver
    from segundea.normalizar.texto import limpiar
    assert riesgo in riesgos_sin_resolver(limpiar(texto))


@pytest.mark.parametrize("texto", [
    "Sin roturas, sin golpes, batería 100 %, nunca reparado",
    "Nada roto, todo funciona y con caja",
    "Original sin detalles ni caídas. NUNCA se ha caído siempre de manera horizontal",
    "Libre y desvinculado de iCloud, listo para usar. Nunca abierto ni reparado",
    "No modificada, no tocada de software ni de firmware. Ofertas absurdas = bloqueo directo.",
    "Pantalla impecable, funciona al 100%. Sin ningún problema. Cualquier problema me dices",
    "si tienes cualquier duda o problema escríbeme",
    "Batería al 85 %, todo original y funcionando perfectamente",
    "tiene seguro de rotura, robo y pérdida",
    "lo que se muestra roto es el cristal protector",
    "Diseño estilizado. Pantalla táctil integrada. no leer: ps4 ps5 switch",
    "lo vendo por problemas de espacio",
    "Consola Nintendo Switch OLED blanca, en perfectisimas condiciones, siempre con protecciones",
])
def test_red_de_seguridad_no_tumba_frases_positivas(texto):
    from segundea.normalizar.estado import riesgos_sin_resolver
    from segundea.normalizar.texto import limpiar
    assert riesgos_sin_resolver(limpiar(texto)) == []
