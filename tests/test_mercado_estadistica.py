"""Pruebas de la estadística pura del mercado (sin base de datos)."""
from segundea.mercado.estadistica import (ajustar_elasticidad, cuantil, mediana, prob_en,
                                          quitar_atipicos, ratio_para_dias, redondear_precio)


def test_cuantiles_ponderados():
    assert mediana([(1, 1), (2, 1), (3, 1)]) == 2
    assert mediana([(100, 1)]) == 100
    # el peso manda: casi toda la masa en 300
    assert abs(mediana([(100, 0.1), (300, 5), (500, 0.1)]) - 300) < 1e-9
    assert cuantil([], 0.5) is None
    assert cuantil([(10, 1), (20, 1), (30, 1), (40, 1)], 0.25) <= cuantil([(10, 1), (20, 1), (30, 1), (40, 1)], 0.75)


def test_atipicos_fuera():
    datos = [(p, 1) for p in (290, 300, 305, 310, 295, 299, 302, 30, 1500)]
    limpio = [v for v, _ in quitar_atipicos(datos)]
    assert 30 not in limpio and 1500 not in limpio
    assert 290 in limpio and 310 in limpio


def test_atipicos_mad_cero_usa_iqr():
    datos = [(300, 1)] * 6 + [(305, 1), (900, 1)]
    limpio = [v for v, _ in quitar_atipicos(datos)]
    assert 900 not in limpio and 305 in limpio


def test_pocos_datos_no_quita_nada():
    assert len(quitar_atipicos([(10, 1), (1000, 1), (50, 1)])) == 3


def test_curva_y_probabilidad():
    # más barato ⇒ menos días
    assert ratio_para_dias(3, 6, 6) < 1 < ratio_para_dias(21, 6, 6)
    assert prob_en(14, 3, 0.9) > prob_en(14, 30, 0.9)
    b, s, fuente = ajustar_elasticidad([(1, 5, 1)] * 3, 6.0)
    assert (b, fuente) == (6.0, "defecto")


def test_redondeo():
    assert redondear_precio(312.4) == 310
    assert redondear_precio(123.6) == 124
    assert redondear_precio(23.3) == 23.5
