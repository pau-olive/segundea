-- Negociador: canal real de Wallapop (navegador propio). Por defecto sigue en 'borrador'.
-- negociador_modo: 'borrador' (no envía) | 'aprobado' (solo lo que Pau aprueba) | 'auto' (envía solo)
INSERT INTO ajustes (clave, valor) VALUES
  ('mensajes_hora',   '20'),   -- tope duro de mensajes enviados por hora
  ('wallapop_codigo', '""')    -- código de verificación que mete Pau (POST /api/wallapop/codigo); se vacía al usarlo
ON CONFLICT DO NOTHING;
-- Freno propio del chat (separado del radar): ritmo bajo y pausa larga ante captcha/bloqueo
INSERT INTO limitador (clave, tokens, capacidad, por_segundo) VALUES ('wallapop_chat', 2, 2, 0.02)
ON CONFLICT DO NOTHING;
