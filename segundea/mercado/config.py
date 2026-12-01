"""Parámetros del mercado en un solo sitio.

Los valores por defecto están aquí; se pueden sobrescribir desde la tabla `ajustes`:
  - `mercado_pesos`            {"vendido":1.0, "reservado_desaparecido":0.9, ...}  (manual, manda)
  - `mercado_pesos_aprendidos` lo escribe `recalibrar_pesos()` con las ventas propias
  - `mercado_parametros`       {"ventana_dias":60, "descuento_pedido":0.88, ...}
Orden de prioridad de los pesos: manual > aprendido > defecto.
"""
from __future__ import annotations

from ..db import ajuste

# Peso = probabilidad de que el final del anuncio fuera una venta a ese precio.
PESOS_DEFECTO: dict[str, float] = {
    "vendido": 1.0,                  # la plataforma lo marca vendido
    "reservado_desaparecido": 0.9,   # estaba reservado y desaparece
    "bajada_desaparecido": 0.7,      # desaparece poco después de bajar el precio
    "rapido": 0.6,                   # desaparece antes de lo normal a precio normal
    "desaparecido": 0.2,             # desaparece sin más señales: el laboratorio (13/11) vio que son sobre todo
                                     # retiradas de anuncios caros (65 % por encima de las vendidas): poco peso
    "viejo": 0.3,                    # desaparece tras > 60 días sin moverse
    # peso 0 (no cuentan; no se guardan en `ventas`)
    "republicado": 0.0,
    "absurdo": 0.0,
    "tienda": 0.0,
    "roto": 0.0,
    "descartado": 0.0,
    # 13/11: cuenta de un «racimo» de altas recientes (ids casi consecutivos) cuyo anuncio desaparece sin marcarse
    # vendido: casi siempre timos que Wallapop retira en horas (iPhone 17 Pro Max a 620 €: las 16 «ventas» lo eran)
    "estafa": 0.0,
}

PARAMETROS_DEFECTO: dict = {
    "ventana_dias": 60,          # ventas que entran en el cálculo
    "vida_media_dias": 30,       # peso por antigüedad: 0,5 cada 30 días
    "dias_rapido_defecto": 14,   # "rápido" si no hay mediana de días de la ficha
    "dias_viejo": 60,            # "viejo": > 60 días sin moverse
    "min_ventas_mediana_dias": 3,
    "absurdo_bajo": 0.35,        # precio < 35 % de la referencia ⇒ absurdo
    "absurdo_alto": 2.5,         # precio > 250 % de la referencia ⇒ absurdo
    "precio_normal_max": 1.15,   # "a precio normal": ≤ 115 % de la referencia
    "tienda_misma_ficha": 4,     # vendedor con ≥ 4 anuncios de la misma ficha ⇒ tienda
    "tienda_mismo_titulo": 3,    # o ≥ 3 anuncios con el mismo título
    "racimo_prefijo": 7,         # ids de vendedor de Wallapop casi consecutivos comparten los 7 primeros caracteres
    "racimo_min": 2,             # ≥ 2 cuentas «hermanas» vistas a ±7 días ⇒ altas en tanda (como oportunidades)
    "racimo_dias": 7,
    # Venta supuesta (desaparecido, rápido…) por debajo del 75 % de la mediana de las confirmadas (vendido, reservado
    # y desaparecido, propias; en precio de grado B) con al menos 3 confirmadas ⇒ no cuenta (timo retirado).
    "supuesta_min_frac_confirmadas": 0.75,
    "min_confirmadas_filtro": 3,
    "descuento_pedido": 0.88,    # pedido → vendido cuando no hay datos
    "peso_pedido": 0.2,          # peso de cada precio pedido usado como comparable
    "peso_ebay": 0.5,            # eBay vendidos: medio peso
    "peso_propia": 1.5,          # ventas propias: dato seguro, pesa más
    "min_comparables_directos": 5,
    # Regla de Pau: manda lo que SE VENDE. Con ≥ 3 ventas del producto, los anuncios en venta no cuentan
    # (si 10 se venden a 90 € y 300 siguen a 120 € sin venderse, el valor es 90 €).
    "min_ventas_solo": 5,          # laboratorio 13/11 (antes 3): menos sobrevaloradas sin perder aciertos
    "min_ventas_techo": 2,       # con 2 ventas reales (mixto), la venta más alta es techo del valor
    # Mediana «prudente» con fuente de ventas (laboratorio 13/11): oportunidades decide con la mediana de las ventas;
    # con pocas ventas muy dispersas sale alta por azar. Se toma su cota baja a z errores típicos (precios.mediana_prudente).
    # 0,25 (con atípicos a 2,5): sobrevaloradas (fiables) 17,4 → 16,1 %, «dentro ±10 %» 29,2 → 31,1 %, mejor en las dos
    # mitades. 0,5 baja más (15,0 %) pero en los cortes únicos a 6–9 h pierde 3–6 puntos de «dentro»: descartado.
    "z_mediana_ventas": 0.25,
    # Atípicos (z modificado con MAD en escala log; antes 3,0 fijo en precios.py). Laboratorio 13/11: 2,5 gana
    # «dentro ±10 %» (+1 punto) sin subir las sobrevaloradas; 2,0 ya recorta ventas buenas.
    "atipicos_z": 2.5,
    # Sin ventas suficientes se usan los anuncios en venta, pero no los que llevan > 21 días sin venderse
    # o que se han republicado: que no salgan es la prueba de que a ese precio no se vende.
    "mitad_barata_cuantil": 0.4,   # laboratorio 13/11 (antes 0,5)
    "pedido_viejo_dias": 7,       # laboratorio 13/11 (antes 21)
    "elasticidad_defecto": 6.0,  # días ∝ (precio/mediana)^6  → 10 % más barato ≈ 45 % menos días
    "dias_defecto": 14,
    "min_propias_recalibrar": 10,
    # ventas aproximadas (sin historial): anuncios nuevos al día × parte que acaba vendida
    "tasa_venta_defecto": 0.6,   # de cada 10 anuncios que salen, ~6 se venden (se aprende con las ventas reales)
    "dias_seguimiento_fiable": 30,  # a partir de aquí, las ventas reales mandan
    "min_horas_observacion": 24,    # por debajo no se estima: con menos de un día las horas punta inflan el ritmo
    # Grado convertido hacia arriba (p. ej. A sacado de anuncios B × 1,10) sin factor aprendido de VENTAS:
    # solo se aplica esta parte de la subida (0,5 ⇒ A ≈ B × 1,05). Sin datos directos del grado, no se infla.
    "prudencia_subir_grado": 0.5,
    # Packs (2 mandos, varios juegos, cascos, mando Edge…): fuera de la muestra si quedan al menos estos
    # comparables sin pack; si no, entran normalizados (sin el valor de sus extras) y con este peso relativo.
    "min_sin_pack": 3,
    "peso_pack_normalizado": 0.5,
    # Capacidad distinta de la dominante en la ficha (825 GB vs 1 TB, 128 vs 256 GB): fuera si la dominante
    # la declaran al menos este nº de comparables y es al menos esta fracción de los que la declaran.
    "capacidad_min_n": 3,
    "capacidad_min_frac": 0.6,
}

# ───── comparables contaminados (usa `extras`/`problemas` de normalizar; el título solo como red de seguridad) ─────
# Pack: extras muy por encima de lo normal ⇒ no es comparable con la consola «suelta».
PACK_UMBRAL: dict[str, dict[str, float]] = {
    "consolas": {"mandos": 2, "juegos": 2},
}
PACK_ACCESORIOS = {"auriculares", "teclado", "pencil"}      # accesorios caros que inflan el precio
PACK_TITULO = r"\bedge\b|cascos|auriculares|headset|\bpulse\b|psvr|\bvr ?2\b"
# Fuera de la muestra siempre: consola baneada, precintada/sin abrir (es otra cosa: nueva de tienda) y ediciones
# de coleccionista (PS5 «30 Aniversario» a 1.000 €: otro producto, no la consola normal).
EXCLUIR_TITULO = (r"banead|\bbaneo\b|\bban\b|precint|sin abrir|sin desprecintar|"
                  r"aniversario|anniversary|edici[oó]n limitada|limited edition|coleccionista|collector")

# Extras cuando el precio sale de anuncios en venta (fuente 'pedidos'/'mixto'): solo cuenta esta parte de la
# subida (el coeficiente se aprende de lo que PIDEN, que infla). Nunca por encima del p75 de los comparables.
EXTRAS_PRUDENCIA_PEDIDOS = 0.0   # laboratorio 13/11: sin ventas, los extras no suben el precio

# Precio de cada grado respecto a B (por defecto, hasta que haya datos)
FACTOR_GRADO_DEFECTO: dict[str, float] = {"A": 1.10, "B": 1.0, "C": 0.85, "D": 0.60}

# Ajuste por extras como fracción del precio, por unidad sobre la media de los comparables.
#   mandos: por mando de más · juegos: por juego (tope 5) · caja: con/sin · bateria: por punto de %
EXTRAS_DEFECTO: dict[str, dict] = {
    "consolas": {"mandos": 0.07, "juegos": 0.025, "caja": 0.04},
    "moviles": {"caja": 0.03, "bateria": 0.004},
    "lego": {"caja": 0.15},           # Lego con caja vale bastante más
}
EXTRAS_TOPES = {"mandos": 4, "juegos": 5}
AJUSTE_EXTRAS_MAX = 0.35              # el total de extras no mueve más de ±35 %

GRADOS = ("A", "B", "C", "D")


def parametros() -> dict:
    p = dict(PARAMETROS_DEFECTO)
    extra = ajuste("mercado_parametros") or {}
    if isinstance(extra, dict):
        p.update(extra)
    return p


def pesos() -> dict[str, float]:
    p = dict(PESOS_DEFECTO)
    aprendidos = ajuste("mercado_pesos_aprendidos") or {}
    if isinstance(aprendidos, dict):
        p.update({k: float(v) for k, v in (aprendidos.get("pesos") or {}).items() if k in p})
    manual = ajuste("mercado_pesos") or {}
    if isinstance(manual, dict):
        p.update({k: float(v) for k, v in manual.items() if k in p})
    return p
