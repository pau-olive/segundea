-- Externos (eBay vendidos, Back Market): turnos en el limitador compartido y ajustes para activar/desactivar fuentes.
-- ≈ 1 petición cada 4 s por fuente, sin ráfagas.
INSERT INTO limitador (clave, tokens, capacidad, por_segundo) VALUES
  ('ebay',       1, 1, 0.25),
  ('backmarket', 1, 1, 0.25)
ON CONFLICT DO NOTHING;

-- eBay desactivado: ebay.es responde 403 (Akamai Bot Manager) a cualquier petición automática desde el servidor,
-- incluida la portada, y su robots.txt prohíbe /sch/i.html (8/11/2026). Ver segundea/externos/ebay.py.
INSERT INTO ajustes (clave, valor) VALUES
  ('externos_ebay_activo',       'false'),
  ('externos_backmarket_activo', 'true'),
  ('externos_max_fichas',        '30')
ON CONFLICT DO NOTHING;

CREATE INDEX IF NOT EXISTS externos_ficha ON externos (ficha_id, fuente, visto_en);
CREATE INDEX IF NOT EXISTS externos_url ON externos (fuente, url);
