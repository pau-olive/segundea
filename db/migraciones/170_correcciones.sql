-- 13/11/2026 · Correcciones de Pau: el sistema se equivoca y Pau lo corrige; la corrección manda
-- (la renormalización no la pisa) y el sistema aprende de ella (segundea/correcciones.py).
--   ficha        este anuncio es la ficha X                 valor {"ficha_id": 12}
--   grado        su estado real es A/B/C/D                  valor {"grado": "B"}
--   problema     roto, tienda, estafa, accesorio…          valor {"problema": "tienda"}  ("ninguno" = no tiene)
--   venta_falsa  esta «venta» no fue venta                  valor {}
--   precio_venta esta venta fue a X €                       valor {"precio": 230}
--   precio_ficha el valor real de ficha+grado es X € (caduca a los 30 días)   valor {"ficha_id","grado","precio"}
--   chollo_falso esta oportunidad no es un chollo (+motivo) valor {}
CREATE TABLE IF NOT EXISTS correcciones (
  id          serial PRIMARY KEY,
  quien       text NOT NULL DEFAULT 'pau',
  creada_en   timestamptz NOT NULL DEFAULT now(),
  anuncio_id  text REFERENCES anuncios(id) ON DELETE SET NULL,
  tipo        text NOT NULL CHECK (tipo IN ('ficha','grado','problema','venta_falsa','precio_venta','precio_ficha','chollo_falso')),
  valor       jsonb NOT NULL DEFAULT '{}',
  motivo      text,
  aplicada    boolean NOT NULL DEFAULT true,     -- false = deshecha
  deshecha_en timestamptz,
  -- copia del anuncio al corregir: para aprender por parecido aunque el anuncio desaparezca
  titulo      text,
  descripcion text,
  nicho       text,
  vendedor_id text,
  ficha_id    int REFERENCES fichas(id) ON DELETE SET NULL,   -- ficha afectada (la nueva en 'ficha'; la de precio_ficha)
  grado       text CHECK (grado IN ('A','B','C','D')),
  caduca_en   timestamptz,                       -- precio_ficha: creada_en + 30 días
  antes       jsonb                              -- cómo estaba (anuncio/venta/oportunidad) para deshacer
);
CREATE INDEX IF NOT EXISTS correcciones_anuncio ON correcciones (anuncio_id) WHERE aplicada;
CREATE INDEX IF NOT EXISTS correcciones_tipo ON correcciones (tipo, creada_en DESC) WHERE aplicada;
CREATE INDEX IF NOT EXISTS correcciones_precio ON correcciones (ficha_id, grado, creada_en DESC)
  WHERE aplicada AND tipo = 'precio_ficha';
CREATE INDEX IF NOT EXISTS correcciones_titulo_trgm ON correcciones USING gin (titulo gin_trgm_ops);

-- Anuncios normalizados a mano ('pau') o por aprendizaje ('aprendido:<id>'): para encontrarlos al deshacer
CREATE INDEX IF NOT EXISTS anuncios_normalizado_por_corr ON anuncios (normalizado_por)
  WHERE normalizado_por = 'pau' OR normalizado_por LIKE 'aprendido:%';
