"""Oportunidades: vías A (tal cual) y B (con arreglo barato), costes, riesgo, nota, apertura/máximo y simulador.
Márgenes por nicho/subnicho (margen_de) y precio mínimo de venta de un artículo en stock (precio_minimo_venta).
Firmas fijas en CONTRATO.md."""
from .puntuar import puntuar_pendientes, puntuar, simular, caducar, main  # noqa: F401
from .margenes import margen_de, precio_minimo_venta  # noqa: F401
