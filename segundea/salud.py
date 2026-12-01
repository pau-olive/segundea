"""Latidos y avisos de sistema. Cada componente llama a `latido(...)` en cada vuelta buena
y a `fallo(...)` cuando algo va mal. El vigilante avisa si un latido se queda viejo."""
import json
import traceback
from .db import conn


def latido(componente: str, **datos) -> None:
    with conn() as c:
        c.execute("""insert into salud(componente, ultimo_ok, datos) values (%s, now(), %s::jsonb)
                     on conflict (componente) do update set ultimo_ok=now(), datos=salud.datos || excluded.datos""",
                  (componente, json.dumps(datos, default=str)))


def fallo(componente: str, error: BaseException | str) -> None:
    texto = error if isinstance(error, str) else "".join(traceback.format_exception(error))[-4000:]
    with conn() as c:
        c.execute("""insert into salud(componente, ultimo_error, error) values (%s, now(), %s)
                     on conflict (componente) do update set ultimo_error=now(), error=excluded.error""",
                  (componente, texto))


def aviso_sistema(titulo: str, cuerpo: str = "", tipo: str = "sistema", **datos) -> None:
    """Encola un aviso; lo envía segundea.avisos (Telegram/ntfy/push)."""
    with conn() as c:
        c.execute("insert into avisos(tipo, titulo, cuerpo, datos) values (%s,%s,%s,%s::jsonb)",
                  (tipo, titulo, cuerpo, json.dumps(datos, default=str)))
