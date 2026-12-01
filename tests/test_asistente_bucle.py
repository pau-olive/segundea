"""Pruebas del flujo SSE y del bucle de herramientas con un cliente de Anthropic SIMULADO
(no hay ANTHROPIC_API_KEY: no se hace ninguna llamada real)."""
import base64
import copy
import io
import json
import uuid
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from segundea import config
from segundea.asistente import bucle, historial, rutas as rmod
from segundea.db import ajuste, conn, poner_ajuste


# ───────── cliente simulado ─────────

class Bloque:
    def __init__(self, **d):
        self._d = d
        self.type = d["type"]

    def to_json(self):
        return json.dumps(self._d)


class Respuesta:
    def __init__(self, bloques, stop_reason, stop_details=None):
        self.content = [Bloque(**b) for b in bloques]
        self.stop_reason = stop_reason
        self.stop_details = stop_details


class Stream:
    def __init__(self, guion):
        self.guion = guion

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        return self._eventos()

    async def _eventos(self):
        if isinstance(self.guion, Exception):
            raise self.guion
        for b in self.guion.content:
            if b.type == "text":
                for trozo in (b._d["text"][:5], b._d["text"][5:]):
                    if trozo:
                        yield SimpleNamespace(type="text", text=trozo)

    async def get_final_message(self):
        return self.guion


class ClienteFalso:
    """Imita cliente.beta.messages.stream(**params) y guarda los parámetros de cada llamada."""

    def __init__(self, guiones):
        self.guiones = list(guiones)
        self.llamadas = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **params):
        self.llamadas.append(copy.deepcopy(params))
        return Stream(self.guiones.pop(0))


def texto(t, stop="end_turn"):
    return Respuesta([{"type": "thinking", "thinking": "", "signature": "firma1"},
                      {"type": "text", "text": t}], stop)


def uso(nombre, entrada, id_="toolu_1"):
    return Respuesta([{"type": "thinking", "thinking": "", "signature": "firma0"},
                      {"type": "tool_use", "id": id_, "name": nombre, "input": entrada}], "tool_use")


# ───────── utilidades ─────────

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "clave-falsa-de-prueba")
    antes = ajuste("ia_activa", False)
    poner_ajuste("ia_activa", True)
    a = FastAPI()
    a.include_router(rmod.router)
    yield a
    poner_ajuste("ia_activa", antes)


def preguntar(app, cliente, cuerpo):
    app.dependency_overrides[rmod.cliente_anthropic] = lambda: cliente
    with TestClient(app) as tc:
        r = tc.post("/api/asistente", json=cuerpo)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(l[6:]) for l in r.text.split("\n\n") if l.startswith("data: ")]


def filas(conv):
    with conn() as c:
        return c.execute("select rol, contenido from asistente_mensajes where conversacion=%s order by id",
                         (conv,)).fetchall()


@pytest.fixture(autouse=True)
def limpiar_mensajes():
    yield
    with conn() as c:
        c.execute("delete from asistente_mensajes where contenido::text like '%%[contexto]%%' "
                  "or contenido::text like '%%tool_result%%'")


# ───────── desactivado ─────────

def test_desactivado_sin_ia_activa(app):
    poner_ajuste("ia_activa", False)
    ev = preguntar(app, ClienteFalso([]), {"mensaje": "hola"})
    assert ev == [{"tipo": "error", "error": "El asistente está desactivado: falta activar la IA en Ajustes"}]


def test_desactivado_sin_clave(app, monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    ev = preguntar(app, ClienteFalso([]), {"mensaje": "hola"})
    assert ev[0]["error"].startswith("El asistente está desactivado")


# ───────── bucle de herramientas ─────────

def test_bucle_con_herramienta_y_historial_solo_anadiendo(app):
    conv = str(uuid.uuid4())
    cli = ClienteFalso([uso("ver_ajustes", {}), texto("Tu beneficio mínimo es 30 €.")])
    ev = preguntar(app, cli, {"conversacion": conv, "mensaje": "¿qué mínimos tengo?"})
    tipos = [e["tipo"] for e in ev]
    assert tipos == ["herramienta", "texto", "texto", "fin"]
    assert ev[0]["nombre"] == "ver_ajustes"
    assert "".join(e["delta"] for e in ev if e["tipo"] == "texto") == "Tu beneficio mínimo es 30 €."
    assert ev[-1] == {"tipo": "fin", "conversacion": conv}

    # parámetros de la petición según la skill
    p = cli.llamadas[0]
    assert p["model"] == "claude-opus-5-5"
    assert p["thinking"] == {"type": "adaptive"}
    assert p["output_config"] == {"effort": "medium"}
    assert p["fallbacks"] == "default" and p["betas"] == ["server-side-fallback-2026-07-01"]
    assert p["cache_control"] == {"type": "ephemeral"}
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "tool_choice" not in p and "temperature" not in p
    assert all(t["eager_input_streaming"] for t in p["tools"])

    # guardado: user, assistant(tool_use), user(tool_result), assistant(texto)
    f = filas(conv)
    assert [x["rol"] for x in f] == ["user", "assistant", "user", "assistant"]
    assert f[1]["contenido"][1]["type"] == "tool_use"
    assert f[1]["contenido"][0]["signature"] == "firma0"          # thinking guardado tal cual
    res = f[2]["contenido"][0]
    assert res["type"] == "tool_result" and res["tool_use_id"] == "toolu_1" and "is_error" not in res
    assert json.loads(res["content"])["ajustes"]["beneficio_min"] == 30

    # 2.ª pregunta: el historial enviado empieza EXACTAMENTE por lo enviado antes (prefijo intacto)
    cli2 = ClienteFalso([texto("Vale.")])
    preguntar(app, cli2, {"conversacion": conv, "mensaje": "gracias"})
    previo = cli.llamadas[1]["messages"] + [historial.mensaje_api("assistant", f[3]["contenido"])]
    nuevo = cli2.llamadas[0]["messages"]
    assert json.dumps(nuevo[:len(previo)]) == json.dumps(previo)
    assert json.dumps(cli2.llamadas[0]["system"]) == json.dumps(cli.llamadas[0]["system"])
    assert json.dumps(cli2.llamadas[0]["tools"]) == json.dumps(cli.llamadas[0]["tools"])

    # GET: solo lo visible, sin el bloque de contexto
    with TestClient(app) as tc:
        r = tc.get(f"/api/asistente/{conv}").json()
    assert [(m["rol"], m["texto"]) for m in r["mensajes"]] == [
        ("user", "¿qué mínimos tengo?"), ("assistant", "Tu beneficio mínimo es 30 €."),
        ("user", "gracias"), ("assistant", "Vale.")]
    assert all("creado_en" in m for m in r["mensajes"])


def test_herramienta_con_entrada_invalida_devuelve_error_a_claude(app):
    conv = str(uuid.uuid4())
    cli = ClienteFalso([uso("ver_mercado", {"ficha_id": "no-num"}), texto("No pude.")])
    preguntar(app, cli, {"conversacion": conv, "mensaje": "mercado"})
    res = filas(conv)[2]["contenido"][0]
    assert res["is_error"] is True and "integer" in res["content"]


def test_varias_herramientas_en_un_solo_mensaje_de_resultados(app):
    conv = str(uuid.uuid4())
    doble = Respuesta([{"type": "tool_use", "id": "t1", "name": "ver_ajustes", "input": {}},
                       {"type": "tool_use", "id": "t2", "name": "mi_stock", "input": {}}], "tool_use")
    ev = preguntar(app, ClienteFalso([doble, texto("Hecho.")]), {"conversacion": conv, "mensaje": "x"})
    assert [e.get("nombre") for e in ev if e["tipo"] == "herramienta"] == ["ver_ajustes", "mi_stock"]
    f = filas(conv)
    assert [b["tool_use_id"] for b in f[2]["contenido"]] == ["t1", "t2"]


def test_rechazo_no_guarda_respuesta(app):
    conv = str(uuid.uuid4())
    rechazo = Respuesta([], "refusal", SimpleNamespace(category="cyber"))
    ev = preguntar(app, ClienteFalso([rechazo]), {"conversacion": conv, "mensaje": "x"})
    assert ev[-1]["tipo"] == "error" and "cyber" in ev[-1]["error"]
    assert [x["rol"] for x in filas(conv)] == ["user"]


def test_max_tokens_con_tool_use_no_ejecuta(app):
    conv = str(uuid.uuid4())
    cortada = Respuesta([{"type": "tool_use", "id": "t1", "name": "ver_ajustes", "input": {}}], "max_tokens")
    ev = preguntar(app, ClienteFalso([cortada]), {"conversacion": conv, "mensaje": "x"})
    assert [e["tipo"] for e in ev] == ["error"]
    assert [x["rol"] for x in filas(conv)] == ["user"]


def test_json_malo_reintenta_el_turno(app):
    conv = str(uuid.uuid4())
    cli = ClienteFalso([ValueError("json"), texto("Bien.")])
    ev = preguntar(app, cli, {"conversacion": conv, "mensaje": "x"})
    assert ev[-1]["tipo"] == "fin" and len(cli.llamadas) == 2


def test_errores_de_api_encadenados(app):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    ev = preguntar(app, ClienteFalso([anthropic.APIConnectionError(request=req)]), {"mensaje": "x"})
    assert ev == [{"tipo": "error", "error": "No hay conexión con Anthropic."}]
    resp = httpx2.Response(429, request=req, headers={"retry-after": "20"})
    ev = preguntar(app, ClienteFalso([anthropic.RateLimitError("lento", response=resp, body=None)]), {"mensaje": "x"})
    assert "reintenta en 20 s" in ev[0]["error"]
    resp = httpx2.Response(401, request=req)
    ev = preguntar(app, ClienteFalso([anthropic.AuthenticationError("no", response=resp, body=None)]), {"mensaje": "x"})
    assert "clave" in ev[0]["error"]
    resp = httpx2.Response(529, request=req)
    ev = preguntar(app, ClienteFalso([anthropic.APIStatusError("ocupado", response=resp, body=None)]), {"mensaje": "x"})
    assert "no responde" in ev[0]["error"]


def test_fallback_solo_ejecuta_lo_posterior(app):
    """Tras un bloque `fallback`, lo anterior (thinking/tool_use del modelo que rechazó) no se ejecuta
    ni se reenvía; se guarda tal cual."""
    conv = str(uuid.uuid4())
    con_fallback = Respuesta([
        {"type": "thinking", "thinking": "", "signature": "f-opus55"},
        {"type": "tool_use", "id": "viejo", "name": "mi_stock", "input": {}},
        {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-5"}},
        {"type": "tool_use", "id": "nuevo", "name": "ver_ajustes", "input": {}}], "tool_use")
    cli = ClienteFalso([con_fallback, texto("Ok.")])
    ev = preguntar(app, cli, {"conversacion": conv, "mensaje": "x"})
    assert [e["nombre"] for e in ev if e["tipo"] == "herramienta"] == ["ver_ajustes"]
    f = filas(conv)
    assert len(f[1]["contenido"]) == 4                              # guardado completo
    reenviado = cli.llamadas[1]["messages"][1]["content"]
    assert [b["type"] for b in reenviado] == ["fallback", "tool_use"]
    assert [b["tool_use_id"] for b in f[2]["contenido"]] == ["nuevo"]


def test_repara_tool_use_colgado(app):
    conv = uuid.uuid4()
    historial.guardar(conv, "user", [historial.bloque_contexto(), {"type": "text", "text": "a"}])
    historial.guardar(conv, "assistant", [{"type": "tool_use", "id": "colgado", "name": "mi_stock", "input": {}}])
    cli = ClienteFalso([texto("Seguimos.")])
    preguntar(app, cli, {"conversacion": str(conv), "mensaje": "¿sigues?"})
    msgs = cli.llamadas[0]["messages"]
    assert msgs[2]["content"][0] == {"type": "tool_result", "tool_use_id": "colgado", "is_error": True,
                                     "content": "La ejecución se interrumpió antes de terminar."}
    assert [x["rol"] for x in filas(conv)] == ["user", "assistant", "user", "user", "assistant"]


def test_foto_va_como_imagen(app):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "PNG")
    b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    conv = str(uuid.uuid4())
    cli = ClienteFalso([texto("Es un cuadrado rojo.")])
    preguntar(app, cli, {"conversacion": conv, "mensaje": "me lo ofrecen por 180 €", "foto_base64": b64})
    contenido = cli.llamadas[0]["messages"][-1]["content"]
    assert [b["type"] for b in contenido] == ["text", "image", "text"]
    assert contenido[1]["source"]["media_type"] == "image/png"
    with TestClient(app) as tc:
        r = tc.get(f"/api/asistente/{conv}").json()
    assert r["mensajes"][0] == {**r["mensajes"][0], "rol": "user", "texto": "me lo ofrecen por 180 €", "foto": True}


def test_foto_grande_se_reduce():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4000, 3000), "blue").save(buf, "PNG")
    b = historial.bloque_imagen(base64.b64encode(buf.getvalue()).decode())
    assert b["source"]["media_type"] == "image/jpeg"
    with Image.open(io.BytesIO(base64.b64decode(b["source"]["data"]))) as im:
        assert max(im.size) == 2048


def test_foto_no_valida(app):
    ev = preguntar(app, ClienteFalso([]), {"mensaje": "x", "foto_base64": base64.b64encode(b"hola").decode()})
    assert ev[0]["tipo"] == "error" and "foto" in ev[0]["error"]


def test_get_conversacion_inexistente(app):
    with TestClient(app) as tc:
        r = tc.get(f"/api/asistente/{uuid.uuid4()}")
    assert r.status_code == 404 and "error" in r.json()


def test_exigir_token(monkeypatch):
    from fastapi import Depends
    monkeypatch.setattr(config, "API_TOKEN", "secreto")
    a = FastAPI()
    a.include_router(rmod.router, dependencies=[Depends(rmod.exigir_token)])
    with TestClient(a) as tc:
        assert tc.get(f"/api/asistente/{uuid.uuid4()}").status_code == 401
        assert tc.get(f"/api/asistente/{uuid.uuid4()}",
                      headers={"Authorization": "Bearer secreto"}).status_code == 404


# ───────── SDK real de anthropic con transporte HTTP simulado (sin red) ─────────

def _sse_api(eventos):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in eventos).encode()


def _mensaje_sse(bloques, stop):
    ev = [{"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 3000, "output_tokens": 1, "cache_read_input_tokens": 2800,
                  "cache_creation_input_tokens": 0}}}]
    for i, b in enumerate(bloques):
        if b["type"] == "text":
            ev += [{"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}},
                   {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}]
        else:
            ev += [{"type": "content_block_start", "index": i,
                    "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}},
                   {"type": "content_block_delta", "index": i,
                    "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}]
        ev.append({"type": "content_block_stop", "index": i})
    ev += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 50}}, {"type": "message_stop"}]
    return _sse_api(ev)


def test_sdk_real_serializa_y_parsea(app):
    peticiones = []
    respuestas = [_mensaje_sse([{"type": "tool_use", "id": "toolu_9", "name": "mi_stock", "input": {"limit": 5}}], "tool_use"),
                  _mensaje_sse([{"type": "text", "text": "Tienes 1 artículo."}], "end_turn")]

    def manejar(req: httpx2.Request):
        peticiones.append((dict(req.headers), json.loads(req.content)))
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=respuestas.pop(0))

    cliente = anthropic.AsyncAnthropic(api_key="clave-falsa-de-prueba", max_retries=0,
                                       http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(manejar)))
    conv = str(uuid.uuid4())
    ev = preguntar(app, cliente, {"conversacion": conv, "mensaje": "¿qué stock tengo?"})
    assert [e["tipo"] for e in ev] == ["herramienta", "texto", "fin"]
    cab, cuerpo = peticiones[0]
    assert cab["anthropic-beta"] == "server-side-fallback-2026-07-01"
    assert cuerpo["model"] == "claude-opus-5-5" and cuerpo["fallbacks"] == "default" and cuerpo["stream"] is True
    assert cuerpo["thinking"] == {"type": "adaptive"} and cuerpo["output_config"] == {"effort": "medium"}
    assert all(t["eager_input_streaming"] is True for t in cuerpo["tools"])
    # 2.ª petición: assistant(tool_use) + user(tool_result) añadidos al final
    _, cuerpo2 = peticiones[1]
    assert cuerpo2["messages"][:1] == cuerpo["messages"]
    assert cuerpo2["messages"][1]["content"][0]["input"] == {"limit": 5}
    assert cuerpo2["messages"][2]["content"][0]["tool_use_id"] == "toolu_9"
