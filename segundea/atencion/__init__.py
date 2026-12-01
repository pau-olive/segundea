"""Atención a compradores de lo que vende Pau: el bot contesta a TODOS los mensajes de nuestros anuncios.

API pública (contrato, Ampliación 9/11 (c)):
    responder(stock_id, conversacion_id, texto_comprador) -> {"texto","accion","precio"?, ...}
    procesar(mensajes) -> dict      # lo que devuelve canal_wallapop.leer_respuestas()
"""
from .nucleo import enviar_pendientes, pendientes, procesar, responder

__all__ = ["responder", "procesar", "enviar_pendientes", "pendientes"]
