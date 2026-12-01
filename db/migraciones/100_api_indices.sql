-- Índices para las lecturas de la API (resumen, stock, cuentas, avisos, negociaciones, oportunidades)
CREATE INDEX IF NOT EXISTS anuncios_primera_vez ON anuncios (primera_vez);
CREATE INDEX IF NOT EXISTS stock_estado ON stock (estado, comprado_en DESC);
CREATE INDEX IF NOT EXISTS stock_vendido_en ON stock (vendido_en) WHERE estado = 'vendido';
CREATE INDEX IF NOT EXISTS avisos_creado ON avisos (creado_en DESC);
CREATE INDEX IF NOT EXISTS avisos_sin_leer ON avisos (creado_en DESC) WHERE NOT leido;
CREATE INDEX IF NOT EXISTS negociaciones_estado ON negociaciones (estado, actualizada_en DESC);
CREATE INDEX IF NOT EXISTS negociaciones_anuncio ON negociaciones (anuncio_id);
CREATE INDEX IF NOT EXISTS tareas_creada ON tareas (creada_en DESC, tipo);
CREATE INDEX IF NOT EXISTS ventas_anuncio_fecha ON ventas (ficha_id, fecha DESC);
