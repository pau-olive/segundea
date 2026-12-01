"""Pruebas de segundea.externos (contra la base de desarrollo segundea_externos)."""
import pytest
from segundea.db import conn
from segundea import externos
from segundea.externos import backmarket, ebay, comun, emparejar

# Fila real de https://www.backmarket.es/es-es/price-guide/iphone-13 (8/11/2026), sin clases CSS
FILA_BM = '''<tr scope="row"><!----><!--[--><td headers="storage"><span></span><div><!--[-->Almacenamiento de 128 GB<!--]--></div></td><td headers="ECO"><span>Bronce</span><div><!--[--><a href="/es-es/p/iphone-13-128-gb-libre/ec975bb8-df95-43a5-b04d-de63378f4a12" rel="noreferrer noopener" aria-disabled="false"><!--[--><!--[--><span><span><span><!--[-->271,00 €<!--]--></span><!----></span><!----></span><!--]--><!--]--></a><!--]--></div></td><td headers="VERY_GOOD"><span>Buen estado</span><div><!--[--><a href="/es-es/p/iphone-13-128-gb-libre/ef5660d2-6883-4b81-b47d-86e5720687ef" rel="noreferrer noopener" aria-disabled="false"><!--[--><!--[--><span><span><span><!--[-->279,00 €<!--]--></span><!----></span><!----></span><!--]--><!--]--></a><!--]--></div></td><td headers="FLAWLESS"><span>Estado excelente</span><div><!--[--><a href="/es-es/p/iphone-13-128-gb-libre/ec975bb8-df95-43a5-b04d-de63378f4a12" rel="noreferrer noopener" aria-disabled="false"><!--[--><!--[--><span><span><span><!--[-->294,00 €<!--]--></span><!----></span><!----></span><!--]--><!--]--></a><!--]--></div></td><!--]--><!----></tr>'''

HTML_EBAY = '''<ul>
<li class="s-item s-item__pl-on-bottom"><div class="s-item__title"><span>Compra en eBay</span></div>
 <span class="s-item__price">20,00 EUR</span><a href="https://www.ebay.es/itm/123456"></a></li>
<li class="s-item s-item__pl-on-bottom"><a class="s-item__link" href="https://www.ebay.es/itm/987654321?hash=x">
 <div class="s-item__title"><span>Nuevo anuncio</span>Sony PS5 Digital Edition 825GB + mando</div></a>
 <span class="s-item__caption--signal POSITIVE"><span>Vendido  3 nov 2026</span></span>
 <span class="s-item__price"><span class="POSITIVE">295,00 EUR</span></span></li>
<li class="s-item"><a href="https://www.ebay.es/itm/555"><div class="s-item__title">PS5 lote</div></a>
 <span class="s-item__price">10,00 EUR a 50,00 EUR</span></li>
</ul>'''


def test_precio_es():
    assert comun.precio_es("271,00 €") == 271.0
    assert comun.precio_es("1.234,56 €") == 1234.56
    assert comun.precio_es("EUR 35") == 35.0
    assert comun.precio_es("sin precio") is None


def test_parsear_guia_backmarket_real():
    filas = backmarket.parsear_guia(FILA_BM, "iPhone 13")
    assert [(f["grado"], f["precio"]) for f in filas] == [("C", 271.0), ("B", 279.0), ("A", 294.0)]
    assert all(f["titulo"] == "iPhone 13 128 GB" for f in filas)
    assert filas[0]["url"].startswith("https://www.backmarket.es/es-es/p/iphone-13-128-gb-libre/")
    assert filas[0]["estado"] == "Bronce"


def test_guia_para():
    slugs = ["iphone-13", "iphone-13-pro", "galaxy-s22-5g"]
    assert backmarket.guia_para({"modelo": "iPhone 13", "nombre": "iPhone 13 128 GB"}, slugs) == "iphone-13"
    assert backmarket.guia_para({"modelo": "iPhone 13 Pro", "nombre": "iPhone 13 Pro"}, slugs) == "iphone-13-pro"
    assert backmarket.guia_para({"marca": "Samsung", "modelo": "Galaxy S22 5G", "nombre": "x"}, slugs) == "galaxy-s22-5g"
    assert backmarket.guia_para({"modelo": "PS5", "nombre": "PS5 Digital"}, slugs) is None


def test_parsear_ebay_minimo():
    filas = ebay.parsear(HTML_EBAY)
    assert len(filas) == 1
    f = filas[0]
    assert f["titulo"] == "Sony PS5 Digital Edition 825GB + mando"
    assert f["precio"] == 295.0 and f["item_id"] == "987654321"
    assert f["url"] == "https://www.ebay.es/itm/987654321"
    assert (f["fecha"].year, f["fecha"].month, f["fecha"].day) == (2026, 11, 3)


class _Resp:
    def __init__(self, codigo, texto, server="cloudflare"):
        self.status_code, self.text, self.headers = codigo, texto, {"server": server}

    def raise_for_status(self):
        pass


def test_pedir_bloqueo_frena(monkeypatch):
    frenos = []
    monkeypatch.setattr(comun, "esperar_turno", lambda f: None)
    monkeypatch.setattr(comun, "frenar", lambda f, m, motivo: frenos.append((f, m)))
    monkeypatch.setattr(comun.httpx, "get", lambda *a, **k: _Resp(403, "Sorry, this page is not available."))
    with pytest.raises(comun.Bloqueado):
        comun.pedir("backmarket", "https://www.backmarket.es/x")
    assert frenos == [("backmarket", 360)]
    monkeypatch.setattr(comun.httpx, "get", lambda *a, **k: _Resp(404, ""))
    assert comun.pedir("backmarket", "https://www.backmarket.es/x") is None


@pytest.fixture
def fichas_prueba():
    datos = [("prueba|moviles|iphone-13|128gb", "moviles", "Apple", "iPhone 13", "128gb", "iPhone 13 128 GB"),
             ("prueba|moviles|iphone-13|256gb", "moviles", "Apple", "iPhone 13", "256gb", "iPhone 13 256 GB"),
             ("prueba|moviles|iphone-13-pro|128gb", "moviles", "Apple", "iPhone 13 Pro", "128gb", "iPhone 13 Pro 128 GB")]
    ids = []
    with conn() as c:
        for d in datos:
            r = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre) values (%s,%s,%s,%s,%s,%s)
                             on conflict (clave) do update set nombre=excluded.nombre returning id""", d).fetchone()
            ids.append(r["id"])
    yield ids
    with conn() as c:
        c.execute("delete from externos where ficha_id = any(%s)", (ids,))
        c.execute("delete from fichas where id = any(%s)", (ids,))


@pytest.mark.skip(reason="respaldo provisional: segundea.normalizar ya está integrado y crea sus propias fichas")
def test_respaldo_por_nombre(fichas_prueba):
    a, b, pro = fichas_prueba
    r = emparejar._respaldo_por_nombre
    assert r("iPhone 13 128 GB", "moviles", None)["ficha_id"] == a
    assert r("Apple iPhone 13 256GB azul", "moviles", None)["ficha_id"] == b
    assert r("iPhone 13 Pro 128 GB", "moviles", None)["ficha_id"] == pro
    assert r("iPhone 13 mini 128 GB", "moviles", None)["ficha_id"] is None
    assert r("iPhone 13 512 GB", "moviles", None)["ficha_id"] is None


def test_actualizar_externos_sin_red(fichas_prueba, monkeypatch):
    # aísla el parseo/guardado del emparejado real de normalizar (que asigna a sus propias fichas)
    import sys
    monkeypatch.setitem(sys.modules, "segundea.normalizar", None)
    """Back Market simulado con la fila real; una guía, varias fichas; eBay bloqueado no tumba nada."""
    a = fichas_prueba[0]
    monkeypatch.setattr(backmarket, "guias", lambda: ["iphone-13"])
    monkeypatch.setattr(backmarket, "buscar", lambda f: [dict(x, guia="iphone-13") for x in backmarket.parsear_guia(FILA_BM, "iPhone 13")])
    def ebay_bloqueado(f):
        raise comun.Bloqueado("HTTP 403 (prueba)")
    monkeypatch.setattr(ebay, "buscar", ebay_bloqueado)
    n = externos.actualizar_externos(a, forzar_ebay=True)
    assert n == 3
    with conn() as c:
        filas = c.execute("select grado, precio, vendido from externos where ficha_id=%s and fuente='backmarket' order by grado", (a,)).fetchall()
    assert [(f["grado"], float(f["precio"]), f["vendido"]) for f in filas] == [("A", 294.0, False), ("B", 279.0, False), ("C", 271.0, False)]
