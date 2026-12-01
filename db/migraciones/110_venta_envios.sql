-- Ampliación 9/11: a la venta y envíos.
-- envios: lo que me llega (entrada, al comprar) y lo que mando (salida, al vender).
CREATE TABLE IF NOT EXISTS envios (
  id            serial PRIMARY KEY,
  stock_id      int NOT NULL REFERENCES stock(id) ON DELETE CASCADE,
  sentido       text NOT NULL CHECK (sentido IN ('entrada','salida')),
  estado        text NOT NULL DEFAULT 'pendiente'
                CHECK (estado IN ('pendiente','preparando','enviado','en_transito','entregado','confirmado',
                                  'incidencia','devuelto')),
  transportista text,
  seguimiento   text,
  coste         numeric,
  plazo_envio   timestamptz,          -- hasta cuándo tengo que mandarlo (salida)
  creado_en     timestamptz NOT NULL DEFAULT now(),
  enviado_en    timestamptz,
  entregado_en  timestamptz,
  confirmado_en timestamptz,          -- salida confirmada por el comprador ⇒ dinero liberado
  notas         text
);
CREATE INDEX IF NOT EXISTS envios_stock ON envios (stock_id);
CREATE INDEX IF NOT EXISTS envios_estado ON envios (sentido, estado);

ALTER TABLE stock ADD COLUMN IF NOT EXISTS plataformas jsonb NOT NULL DEFAULT '[]';
  -- [{"plataforma":"wallapop","url":..,"item_id":..,"precio":..,"desde":..}]
ALTER TABLE stock ADD COLUMN IF NOT EXISTS precio_sugerido numeric;
ALTER TABLE stock ADD COLUMN IF NOT EXISTS bajadas jsonb NOT NULL DEFAULT '[]';
  -- [{"de":..,"a":..,"en":..}]
