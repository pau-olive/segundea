-- 13/11/2026 · Reputación del vendedor (Pau: casi todos los «chollos» eran de cuentas sin ninguna valoración).
-- La rellena el radar (segundea/radar/vendedores.py) con GET /users/{id}/stats, solo para los vendedores de
-- oportunidades visibles, y la usa oportunidades (banderas vendedor_*, nota) y la API (filtros).
--   valoraciones  counters.reviews        nota       rating_average (0-5; 0 si no tiene)
--   vendidos      max(counters.sells, counters.sold)   compras counters.buys   publicados counters.publish
--   denuncias     counters.reports_received            top    anuncios.raw.is_top_profile
--   tipo / registrado_en: GET /users/{id} da 404 sin sesión (13/11), quedan a null de momento
CREATE TABLE IF NOT EXISTS vendedores (
  id             text PRIMARY KEY,
  valoraciones   int,
  nota           numeric,
  vendidos       int,
  compras        int,
  publicados     int,
  denuncias      int,
  tipo           text,
  top            boolean,
  registrado_en  timestamptz,
  raw            jsonb,
  actualizado_en timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS vendedores_actualizado ON vendedores (actualizado_en);
CREATE INDEX IF NOT EXISTS anuncios_vendedor ON anuncios (vendedor_id);
