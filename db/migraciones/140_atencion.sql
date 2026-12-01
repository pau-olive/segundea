-- Atención a compradores: una fila por chat de un comprador en uno de NUESTROS anuncios (stock publicado).
CREATE TABLE IF NOT EXISTS conversaciones_venta (
  id              serial PRIMARY KEY,
  stock_id        int NOT NULL REFERENCES stock(id) ON DELETE CASCADE,
  plataforma      text NOT NULL DEFAULT 'wallapop',
  conversacion_id text NOT NULL,                 -- id del chat en la plataforma
  comprador       text,                          -- nombre o id del comprador (lo que dé la plataforma)
  estado          text NOT NULL DEFAULT 'abierta'
                  CHECK (estado IN ('abierta','oferta','acordada','vendida','humano','cerrada')),
  precio_ofrecido numeric,                       -- última cifra del comprador
  precio_acordado numeric,
  precio_actual   numeric,                       -- nuestra última contraoferta
  mensajes        jsonb NOT NULL DEFAULT '[]',
    -- [{"de":"comprador|bot|pau","texto":"..","en":iso,"id_mensaje":..,
    --   "enviado":bool,"aprobado":bool,"programado_para":iso,"accion":..,"precio":n,"obsoleto":bool}]
  datos           jsonb NOT NULL DEFAULT '{}',
    -- {"escalera":[..],"suelo":n,"publicado":n,"paso":n,"usadas":[..],"marca":"insulto|spam",
    --  "topes":n,"ultimo_aviso":iso}
  motivo_humano   text,
  programado_para timestamptz,                   -- cuándo saldría el borrador pendiente (hora humana)
  creada_en       timestamptz NOT NULL DEFAULT now(),
  actualizada_en  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (plataforma, conversacion_id)
);
CREATE INDEX IF NOT EXISTS conversaciones_venta_estado ON conversaciones_venta (estado, actualizada_en);
CREATE INDEX IF NOT EXISTS conversaciones_venta_stock ON conversaciones_venta (stock_id);
