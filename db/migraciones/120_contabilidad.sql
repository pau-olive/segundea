-- Ampliación 9/11 (b): contabilidad (orientativa; la revisa el gestor).
CREATE TABLE IF NOT EXISTS gastos (
  id            serial PRIMARY KEY,
  fecha         date NOT NULL,
  concepto      text NOT NULL,
  categoria     text NOT NULL DEFAULT 'otros'
                CHECK (categoria IN ('material','envios','herramientas','cuota_autonomo','gestoria','ia_software',
                                     'transporte','otros')),
  importe       numeric(12,2) NOT NULL CHECK (importe >= 0),          -- total pagado (IVA incluido)
  iva_soportado numeric(12,2) NOT NULL DEFAULT 0 CHECK (iva_soportado >= 0),
  deducible     boolean NOT NULL DEFAULT true,
  stock_id      int REFERENCES stock(id) ON DELETE SET NULL,          -- si es de un artículo concreto
  proveedor     text,
  justificante  text,                                                 -- ruta relativa: AAAA/MM/fichero
  notas         text,
  creado_en     timestamptz NOT NULL DEFAULT now(),
  CHECK (iva_soportado <= importe)
);
CREATE INDEX IF NOT EXISTS gastos_fecha ON gastos (fecha);
CREATE INDEX IF NOT EXISTS gastos_stock ON gastos (stock_id);

ALTER TABLE stock ADD COLUMN IF NOT EXISTS factura_compra text;     -- justificante (ruta relativa)
ALTER TABLE stock ADD COLUMN IF NOT EXISTS factura_venta text;
-- plataforma por la que se vendió (DAC7); si es NULL se toma la última de stock.plataformas
ALTER TABLE stock ADD COLUMN IF NOT EXISTS plataforma_venta text;

CREATE INDEX IF NOT EXISTS stock_comprado_en ON stock (comprado_en);
