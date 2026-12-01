"""segundea.mercado: ventas detectadas, precio real por ficha y grado, curva y confianza.

Funciones públicas (firmas del CONTRATO):
    detectar_ventas() -> int
    recalcular(ficha_id: int | None = None) -> int
    estimar(ficha_id: int, grado: str, extras: dict | None = None) -> dict
"""
from .estimar import estimar
from .precios import recalcular
from .ventas import detectar_ventas, recalibrar_pesos

__all__ = ["detectar_ventas", "recalcular", "estimar", "recalibrar_pesos", "main"]


def main(args=None) -> None:
    """`python -m segundea.mercado [ficha_id]`: detecta ventas y recalcula (una vez)."""
    import sys
    args = sys.argv[1:] if args is None else args
    from .. import salud
    try:
        n_v = detectar_ventas()
        n_p = recalcular(int(args[0]) if args else None)
        salud.latido("mercado", ventas=n_v, precios=n_p)
        print(f"ventas: {n_v} · filas de precios: {n_p}")
    except Exception as e:  # noqa: BLE001
        salud.fallo("mercado", e)
        raise


if __name__ == "__main__":
    main()
