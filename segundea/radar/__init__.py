"""Radar de Wallapop: novedades, detalle, seguimiento y republicados.

Funciones públicas (firmas fijas del contrato):
    buscar(keywords, nicho=None, paginas=1, busqueda_id=None) -> list[str]
    revisar(anuncio_ids) -> {"revisados": n, "cambios": m}
    detalle(anuncio_id) -> dict | None
"""
from .. import config
from .busqueda import buscar
from .seguimiento import detalle, revisar

if config.DEMO:
    # Modo demo: sin red. Las tareas (tasar, actualizar) trabajan solo con los datos inventados de la base.
    def buscar(keywords, nicho=None, paginas=1, busqueda_id=None):  # noqa: F811
        return []

    def revisar(anuncio_ids):  # noqa: F811
        return {"revisados": 0, "cambios": 0}

    def detalle(anuncio_id):  # noqa: F811
        return None

__all__ = ["buscar", "revisar", "detalle"]
