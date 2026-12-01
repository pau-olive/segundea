-- Segundea · avisos: seguimiento del envío por canal, incidentes del vigilante y estado interno.

-- Envío por canal (reintentos sin duplicados): canales = {"telegram":{"ok":ts,"mensaje_id":n},"ntfy":{"error":".."}}
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS canales       jsonb NOT NULL DEFAULT '{}';
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS intentos      int   NOT NULL DEFAULT 0;
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS ultimo_intento timestamptz;
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS error_envio   text;
CREATE INDEX IF NOT EXISTS avisos_pendientes ON avisos (creado_en) WHERE enviado_en IS NULL;

-- Incidentes del vigilante: uno abierto por clave; se avisa al abrir y al cerrar (recuperado).
CREATE TABLE IF NOT EXISTS avisos_incidentes (
  clave        text PRIMARY KEY,          -- 'latido:radar', 'limitador:wallapop', 'sin_anuncios', ...
  abierto      boolean NOT NULL DEFAULT true,
  desde        timestamptz NOT NULL DEFAULT now(),
  hasta        timestamptz,
  titulo       text NOT NULL,
  detalle      text,
  limpio_veces int NOT NULL DEFAULT 0,    -- vueltas seguidas sin el problema (histéresis antes de cerrar)
  veces        int NOT NULL DEFAULT 1     -- cuántas veces se ha abierto
);

-- Estado interno del proceso de avisos (offset de Telegram, último resumen, muestras del vigilante...)
CREATE TABLE IF NOT EXISTS avisos_estado (
  clave       text PRIMARY KEY,
  valor       jsonb NOT NULL,
  actualizado timestamptz NOT NULL DEFAULT now()
);
