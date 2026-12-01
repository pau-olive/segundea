"""segundea.normalizar — anuncio → ficha + grado + extras + problemas (reglas; IA opcional).

Funciones públicas (contrato):
    normalizar_pendientes(limite=500) -> int
    normalizar_anuncio(anuncio_id) -> dict
    identificar(texto, nicho=None) -> dict
"""
from .nucleo import identificar, normalizar_anuncio, normalizar_pendientes  # noqa: F401

__all__ = ["identificar", "normalizar_anuncio", "normalizar_pendientes"]
