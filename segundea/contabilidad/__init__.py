"""segundea.contabilidad: libro de ingresos y gastos, IVA REBU operación a operación, modelos 303 y 130
ORIENTATIVOS, DAC7 por plataforma y plazos trimestrales. Lo revisa el gestor: no es asesoramiento fiscal.

Funciones públicas:
    libro(desde=None, hasta=None, tipo=None) -> dict      # {"items": [...], "totales": {...}}
    trimestre(anio, t) -> dict                            # = GET /api/contabilidad/trimestre
    anio(anio) -> dict                                    # 4 trimestres + total + DAC7
    dac7(anio) -> list[dict]                              # por plataforma: ventas, importe, estado, aviso
    proximo_plazo(hoy) -> dict                            # siguiente plazo 303/130 y días que faltan
"""
from .calculo import proximo_plazo, plazo, plazo_efectivo
from .libro import anio, dac7, libro, trimestre

__all__ = ["libro", "trimestre", "anio", "dac7", "proximo_plazo", "plazo", "plazo_efectivo"]
