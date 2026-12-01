-- segundea.mercado: lista de comparables usados y de dónde sale el precio de cada fila de `precios`
ALTER TABLE precios ADD COLUMN IF NOT EXISTS comparables jsonb NOT NULL DEFAULT '[]';  -- ids de anuncio/externo, más pesados primero
ALTER TABLE precios ADD COLUMN IF NOT EXISTS fuente text;  -- 'ventas' | 'ventas_ajustadas' | 'mixto' | 'pedidos'
