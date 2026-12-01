-- Radar: marca del último barrido profundo semanal por búsqueda
ALTER TABLE busquedas ADD COLUMN IF NOT EXISTS barrido_en timestamptz;
-- Limitador aparte para las fotos del CDN de Wallapop (cdn.wallapop.com), para que bajar
-- la miniatura que sirve para el hash perceptual no gaste el presupuesto de la API.
INSERT INTO limitador (clave, tokens, capacidad, por_segundo) VALUES ('wallapop_cdn', 5, 5, 1.0)
ON CONFLICT DO NOTHING;
