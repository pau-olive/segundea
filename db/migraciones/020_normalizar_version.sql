-- segundea.normalizar: versión de reglas con la que se normalizó cada anuncio y re-normalizar
-- automáticamente cuando cambian título, descripción o condición (p. ej. tras radar.detalle()).
ALTER TABLE anuncios ADD COLUMN IF NOT EXISTS norm_version int;
CREATE INDEX IF NOT EXISTS anuncios_norm_version ON anuncios (norm_version) WHERE normalizado_por = 'reglas';

CREATE OR REPLACE FUNCTION anuncios_renormalizar() RETURNS trigger AS $$
BEGIN
  IF NEW.titulo IS DISTINCT FROM OLD.titulo
     OR NEW.descripcion IS DISTINCT FROM OLD.descripcion
     OR NEW.condicion IS DISTINCT FROM OLD.condicion THEN
    NEW.normalizado_en := NULL;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS anuncios_renormalizar ON anuncios;
CREATE TRIGGER anuncios_renormalizar BEFORE UPDATE OF titulo, descripcion, condicion ON anuncios
  FOR EACH ROW EXECUTE FUNCTION anuncios_renormalizar();
