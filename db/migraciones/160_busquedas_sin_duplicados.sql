-- 12/11/2026 · Las búsquedas se duplicaban en cada `migrar` (UNIQUE no salta con categoria_id NULL):
-- había 7 copias de cada una. Se reapuntan los anuncios a la primera y se borran las copias.
WITH canon AS (
  SELECT id, min(id) OVER (PARTITION BY plataforma, nicho, keywords, coalesce(categoria_id, -1)) AS buena FROM busquedas)
UPDATE anuncios a SET busqueda_id = canon.buena FROM canon WHERE a.busqueda_id = canon.id AND canon.id <> canon.buena;

WITH canon AS (
  SELECT id, plataforma, nicho, keywords, categoria_id,
         min(id) OVER (PARTITION BY plataforma, nicho, keywords, coalesce(categoria_id, -1)) AS buena,
         min(ultima_vez) OVER (PARTITION BY plataforma, nicho, keywords, coalesce(categoria_id, -1)) AS uv
  FROM busquedas)
DELETE FROM busquedas b USING canon WHERE b.id = canon.id AND canon.id <> canon.buena;

CREATE UNIQUE INDEX IF NOT EXISTS busquedas_unica ON busquedas (plataforma, nicho, keywords, coalesce(categoria_id, -1));

-- Más búsquedas (Pau, 12/11): más modelos ⇒ más anuncios seguidos ⇒ más ventas detectadas al día.
INSERT INTO busquedas (nicho, keywords, cada_seg) VALUES
  ('consolas','ps5 slim',300), ('consolas','ps5 pro',300), ('consolas','ps5 digital',300),
  ('consolas','xbox series x',300), ('consolas','xbox series s',300), ('consolas','switch lite',300),
  ('consolas','nintendo switch 2',300), ('consolas','ps4 pro',600), ('consolas','ps4 slim',600),
  ('consolas','steam deck oled',600),
  ('moviles','iphone 11',300), ('moviles','iphone 12',300), ('moviles','iphone 14 pro',300),
  ('moviles','iphone 15 pro',300), ('moviles','iphone 16',300), ('moviles','iphone 16 pro',300),
  ('moviles','iphone 17',600), ('moviles','galaxy s23',300), ('moviles','galaxy s24',300),
  ('moviles','galaxy s25',300), ('moviles','ipad air',300), ('moviles','ipad pro',300),
  ('moviles','ipad mini',600), ('moviles','pixel 9',600), ('moviles','pixel 10',600),
  ('lego','lego marvel',600), ('lego','lego ninjago',600), ('lego','lego icons',600),
  ('lego','lego ideas',600), ('lego','lego friends',600), ('lego','lego super mario',600)
ON CONFLICT DO NOTHING;

-- Límite de Wallapop: de 0,8 a 1,5 peticiones/s de media (~5.400/h), ráfagas de 15.
UPDATE limitador SET por_segundo = 1.5, capacidad = 15 WHERE clave = 'wallapop';
