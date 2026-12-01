-- Oportunidades: distancia guardada (filtro «mano» de la API), registro de descartes
-- (para no re-evaluar en bucle y poder explicar por qué un anuncio no sale) y ajustes de costes.

ALTER TABLE oportunidades ADD COLUMN IF NOT EXISTS distancia_km numeric;
CREATE INDEX IF NOT EXISTS oportunidades_estado_calc ON oportunidades (estado, calculada_en);

CREATE TABLE IF NOT EXISTS oportunidades_descartes (
  anuncio_id  text PRIMARY KEY REFERENCES anuncios(id) ON DELETE CASCADE,
  evaluada_en timestamptz NOT NULL DEFAULT now(),
  motivo      text NOT NULL,            -- 'sin_ficha','problema:pantalla_rota','confianza_baja','beneficio_bajo',...
  detalle     jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS oportunidades_descartes_motivo ON oportunidades_descartes (motivo);

INSERT INTO ajustes (clave, valor) VALUES
  ('material_medio',   '{"consolas":1.5,"moviles":1,"lego":1.5}'),   -- embalaje, limpieza, etiquetas por artículo
  ('envio_venta_medio','{"consolas":0,"moviles":0,"lego":0}'),       -- lo paga el comprador en Wallapop
  ('horas_base',       '{"consolas":0.5,"moviles":0.5,"lego":0.75}') -- probar, fotos, publicar, empaquetar
ON CONFLICT DO NOTHING;
