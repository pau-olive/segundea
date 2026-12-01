-- Márgenes por nicho y subnicho (Ampliación 9/11 c). Lo usan oportunidades, negociador, «a la venta» y atención.
-- neto_min/rent_min sustituyen a beneficio_min/rentabilidad_min (que quedan como último respaldo);
-- rent_objetivo = la rentabilidad a la que apunta la apertura de la negociación.
-- Opcional por entrada: neto_min_arreglo (mínimo en la vía B; por defecto neto_min + 20, o neto_min si solo_con_arreglo).
INSERT INTO ajustes (clave, valor) VALUES ('margenes', '{
  "consolas":        {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.25},
  "mandos":          {"neto_min": 12, "rent_min": 0.20, "rent_objetivo": 0.35, "solo_con_arreglo": true},
  "moviles":         {"neto_min": 35, "rent_min": 0.12, "rent_objetivo": 0.20},
  "tablets":         {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.22},
  "lego":            {"neto_min": 15, "rent_min": 0.20, "rent_objetivo": 0.35},
  "lego_precintado": {"neto_min": 25, "rent_min": 0.30, "rent_objetivo": 0.60},
  "_defecto":        {"neto_min": 30, "rent_min": 0.20, "rent_objetivo": 0.25}
}'::jsonb)
ON CONFLICT (clave) DO NOTHING;
