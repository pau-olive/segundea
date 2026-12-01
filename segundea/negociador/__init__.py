"""Negociador de Segundea (modo borrador): preguntas de estado, oferta, contraoferta y acuerdo.

API pública (contrato):
    preparar(anuncio_id) -> int
    siguiente_mensaje(negociacion_id, texto_vendedor=None) -> dict
"""
from .nucleo import preparar, siguiente_mensaje

__all__ = ["preparar", "siguiente_mensaje"]
