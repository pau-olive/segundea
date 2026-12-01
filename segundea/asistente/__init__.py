"""Asistente de Segundea: chat con Claude Opus (config.MODELO_ASISTENTE) y herramientas sobre la base en vivo.

Uso desde la API:  from segundea.asistente import router;  app.include_router(router)
Solo funciona con ajustes.ia_activa = true y ANTHROPIC_API_KEY; si no, responde un evento de error.
"""
from .rutas import cliente_anthropic, exigir_token, router

__all__ = ["router", "exigir_token", "cliente_anthropic"]
