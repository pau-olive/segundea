-- Ventas aproximadas por artículo desde el primer día (11/11, Pau: «quiero también un cálculo de ventas aproximadas»).
-- Mercado estable ⇒ lo que entra ≈ lo que sale: anuncios nuevos al día × parte que acaba vendida.
-- ventas_mes pasa a ser la MEJOR cifra: las reales cuando el radar lleva ≥ 30 días siguiendo el nicho;
-- antes, la mayor entre reales y estimadas (con fuente_ventas = 'estimadas').
ALTER TABLE precios ADD COLUMN IF NOT EXISTS ventas_mes_reales numeric;  -- solo ventas detectadas (historial)
ALTER TABLE precios ADD COLUMN IF NOT EXISTS ventas_mes_est numeric;     -- nuevos/día × 30 × tasa de venta
ALTER TABLE precios ADD COLUMN IF NOT EXISTS llegadas_dia numeric;       -- anuncios nuevos al día (sin republicados ni duplicados)
ALTER TABLE precios ADD COLUMN IF NOT EXISTS dias_venta_est numeric;     -- activos / salidas al día (ley de Little)
ALTER TABLE precios ADD COLUMN IF NOT EXISTS fuente_ventas text;         -- 'reales' | 'estimadas'
