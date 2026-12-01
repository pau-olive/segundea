-- Segundea · esquema de la base de datos (Postgres 16)
-- Fuente única de verdad. Cambios: añadir migraciones en db/migraciones/NNN_*.sql, nunca editar a mano en prod.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ───────────── Configuración ─────────────
CREATE TABLE IF NOT EXISTS ajustes (
  clave       text PRIMARY KEY,
  valor       jsonb NOT NULL,
  actualizado timestamptz NOT NULL DEFAULT now()
);

-- Qué busca el radar (una fila por búsqueda)
CREATE TABLE IF NOT EXISTS busquedas (
  id           serial PRIMARY KEY,
  plataforma   text NOT NULL DEFAULT 'wallapop',
  nicho        text NOT NULL,              -- 'consolas' | 'moviles' | 'lego' | ...
  keywords     text,                       -- texto de búsqueda (o NULL si solo categoría)
  categoria_id int,                        -- id de categoría de Wallapop (opcional)
  precio_min   numeric,
  precio_max   numeric,
  activa       boolean NOT NULL DEFAULT true,
  cada_seg     int NOT NULL DEFAULT 180,   -- cada cuánto buscar novedades
  ultima_vez   timestamptz,
  UNIQUE (plataforma, nicho, keywords, categoria_id)
);

-- ───────────── Mercado ─────────────
-- Producto normalizado ("ficha"): modelo + configuración. El ESTADO (grado) va aparte.
CREATE TABLE IF NOT EXISTS fichas (
  id         serial PRIMARY KEY,
  clave      text NOT NULL UNIQUE,   -- p.ej. 'consolas|sony|ps5|digital'  ·  'lego|75192'  ·  'moviles|apple|iphone-13|128gb'
  nicho      text NOT NULL,
  marca      text,
  modelo     text NOT NULL,
  variante   text,                   -- 'digital', '128gb', ...
  nombre     text NOT NULL,          -- legible: 'PS5 Digital'
  atributos  jsonb NOT NULL DEFAULT '{}',
  creada_en  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS fichas_nombre_trgm ON fichas USING gin (nombre gin_trgm_ops);

-- Cada anuncio visto en cualquier plataforma
CREATE TABLE IF NOT EXISTS anuncios (
  id               text PRIMARY KEY,           -- '<plataforma>:<item_id>'
  plataforma       text NOT NULL,
  item_id          text NOT NULL,
  nicho            text,
  busqueda_id      int REFERENCES busquedas(id),
  titulo           text NOT NULL,
  descripcion      text,
  precio           numeric NOT NULL,
  moneda           text NOT NULL DEFAULT 'EUR',
  precio_inicial   numeric NOT NULL,
  categoria_id     int,
  vendedor_id      text,
  ciudad           text, cp text, region text,
  lat              double precision, lon double precision,
  envio            boolean,
  condicion        text,                       -- tal cual la da la plataforma ('as_good_as_new', ...)
  atributos        jsonb NOT NULL DEFAULT '{}',-- marca/modelo/color... de la plataforma
  imagenes         jsonb NOT NULL DEFAULT '[]',-- urls
  foto_hash        text,                       -- hash perceptual de la 1.ª foto (detectar republicados)
  url              text,
  publicado_en     timestamptz,
  modificado_en    timestamptz,
  primera_vez      timestamptz NOT NULL DEFAULT now(),
  ultima_vez       timestamptz NOT NULL DEFAULT now(),   -- última vez visto vivo
  ultima_revision  timestamptz,
  proxima_revision timestamptz,
  estado           text NOT NULL DEFAULT 'activo'
                   CHECK (estado IN ('activo','reservado','vendido','desaparecido','republicado','descartado')),
  fin_en           timestamptz,                -- cuándo dejó de estar activo
  vistas           int, favoritos int, conversaciones int,
  republicado_de   text REFERENCES anuncios(id),
  -- normalización (la rellena segundea.normalizar)
  ficha_id         int REFERENCES fichas(id),
  grado            text CHECK (grado IN ('A','B','C','D')),
  extras           jsonb NOT NULL DEFAULT '{}',   -- {"mandos":2,"caja":true,"juegos":3,"bateria":88}
  problemas        jsonb NOT NULL DEFAULT '[]',   -- ["icloud","sin_probar","pantalla_rota",...]
  arreglable       jsonb NOT NULL DEFAULT '[]',   -- ids de arreglos aplicables
  conf_norm        numeric,                       -- 0..1
  normalizado_por  text,                          -- 'reglas' | 'haiku' | 'opus'
  normalizado_en   timestamptz,
  raw              jsonb
);
CREATE INDEX IF NOT EXISTS anuncios_estado_rev ON anuncios (estado, proxima_revision);
CREATE INDEX IF NOT EXISTS anuncios_ficha ON anuncios (ficha_id, grado, estado);
CREATE INDEX IF NOT EXISTS anuncios_sin_norm ON anuncios (normalizado_en) WHERE normalizado_en IS NULL;
CREATE INDEX IF NOT EXISTS anuncios_vendedor ON anuncios (vendedor_id);
CREATE INDEX IF NOT EXISTS anuncios_foto_hash ON anuncios (foto_hash);
CREATE INDEX IF NOT EXISTS anuncios_titulo_trgm ON anuncios USING gin (titulo gin_trgm_ops);

-- Todo lo que le pasa a un anuncio
CREATE TABLE IF NOT EXISTS historial (
  id         bigserial PRIMARY KEY,
  anuncio_id text NOT NULL REFERENCES anuncios(id) ON DELETE CASCADE,
  en         timestamptz NOT NULL DEFAULT now(),
  tipo       text NOT NULL CHECK (tipo IN ('alta','precio','reservado','desreservado','vendido','desaparecido','reaparecido','republicado','contadores')),
  antes      jsonb, despues jsonb
);
CREATE INDEX IF NOT EXISTS historial_anuncio ON historial (anuncio_id, en);

-- Ventas detectadas (una por anuncio terminado con peso > 0)
CREATE TABLE IF NOT EXISTS ventas (
  anuncio_id   text PRIMARY KEY REFERENCES anuncios(id) ON DELETE CASCADE,
  ficha_id     int REFERENCES fichas(id),
  grado        text,
  precio       numeric NOT NULL,     -- último precio visto
  peso         numeric NOT NULL,     -- probabilidad de que fuera venta (0..1)
  motivo       text NOT NULL,        -- 'vendido','reservado_desaparecido','bajada_desaparecido','rapido','viejo'
  dias         numeric,              -- días publicado hasta el fin
  fecha        timestamptz NOT NULL, -- fin_en
  propia       boolean NOT NULL DEFAULT false   -- venta nuestra (dato seguro)
);
CREATE INDEX IF NOT EXISTS ventas_ficha ON ventas (ficha_id, grado, fecha);

-- Precio calculado por ficha+grado y día (lo escribe segundea.mercado)
CREATE TABLE IF NOT EXISTS precios (
  ficha_id     int NOT NULL REFERENCES fichas(id),
  grado        text NOT NULL,          -- 'A'..'D' o '*' (todos ajustados)
  fecha        date NOT NULL,
  mediana      numeric, media numeric, p25 numeric, p40 numeric, p75 numeric,
  rapido       numeric,                -- se vende en ~3 días
  maximo       numeric,                -- tarda >3 semanas
  n_comparables int NOT NULL DEFAULT 0,
  ventas_mes   numeric,                -- suma de pesos últimos 30 d
  dias_mediana numeric,
  activos      int,
  rotacion     numeric,                -- ventas_mes / activos
  tendencia    numeric,                -- % mes contra mes anterior
  confianza    text CHECK (confianza IN ('alta','media','baja')),
  curva        jsonb,                  -- [{"precio":255,"dias":6,"p14":0.8},...]
  ajustes      jsonb,                  -- {"extra:mando":20,"grado:A":+30,...}
  calculado_en timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (ficha_id, grado, fecha)
);

-- Datos externos (eBay vendidos, Back Market, tiendas)
CREATE TABLE IF NOT EXISTS externos (
  id        bigserial PRIMARY KEY,
  fuente    text NOT NULL,     -- 'ebay_vendido','backmarket','tienda'
  ficha_id  int REFERENCES fichas(id),
  grado     text,
  titulo    text, precio numeric NOT NULL, vendido boolean, fecha timestamptz, url text,
  raw       jsonb, visto_en timestamptz NOT NULL DEFAULT now()
);

-- ───────────── Negocio ─────────────
CREATE TABLE IF NOT EXISTS arreglos (
  id            text PRIMARY KEY,      -- 'joystick_drift', 'limpieza_pasta', ...
  nombre        text NOT NULL,
  nichos        text[] NOT NULL,
  coste_pieza   numeric NOT NULL,
  minutos       int NOT NULL,
  exito         numeric NOT NULL,      -- 0..1 (se recalcula con los arreglos reales)
  grado_desde   text, grado_hasta text,
  detecta       jsonb NOT NULL DEFAULT '[]',  -- palabras/patrones que lo detectan en el anuncio
  activo        boolean NOT NULL DEFAULT true,
  se_hacer      boolean NOT NULL DEFAULT false -- Pau lo marca en ajustes
);

CREATE TABLE IF NOT EXISTS oportunidades (
  anuncio_id     text PRIMARY KEY REFERENCES anuncios(id) ON DELETE CASCADE,
  calculada_en   timestamptz NOT NULL DEFAULT now(),
  via            text NOT NULL CHECK (via IN ('A','B')),   -- A tal cual · B con arreglo
  arreglo_id     text REFERENCES arreglos(id),
  precio_compra  numeric NOT NULL,     -- precio actual pedido
  precio_venta   numeric NOT NULL,     -- realista (conservador)
  costes         numeric NOT NULL,     -- envíos+comisiones+pieza+horas+riesgo
  beneficio      numeric NOT NULL,
  rentabilidad   numeric NOT NULL,     -- beneficio / inversión
  dias_venta     numeric,
  prob_14d       numeric,
  riesgo         text NOT NULL CHECK (riesgo IN ('bajo','medio','alto')),
  banderas       jsonb NOT NULL DEFAULT '[]',
  nota           numeric NOT NULL,     -- 0..100, orden de la lista
  apertura       numeric,              -- oferta inicial sugerida
  maximo         numeric,              -- no pagar más de esto
  desglose       jsonb NOT NULL,       -- {"A":{...},"B":{...}} con cada coste
  estado         text NOT NULL DEFAULT 'nueva'
                 CHECK (estado IN ('nueva','vista','negociando','aprobada','comprada','descartada','caducada')),
  avisada_en     timestamptz
);
CREATE INDEX IF NOT EXISTS oportunidades_nota ON oportunidades (estado, nota DESC);

CREATE TABLE IF NOT EXISTS negociaciones (
  id             serial PRIMARY KEY,
  anuncio_id     text NOT NULL REFERENCES anuncios(id),
  estado         text NOT NULL DEFAULT 'preparada'
                 CHECK (estado IN ('preparada','preguntando','ofertado','contraoferta','cerrada','perdida','humano','cancelada')),
  modo           text NOT NULL DEFAULT 'borrador' CHECK (modo IN ('borrador','auto')),
  apertura       numeric, maximo numeric, precio_actual numeric, precio_acordado numeric,
  mensajes       jsonb NOT NULL DEFAULT '[]',  -- [{"de":"bot|vendedor|pau","texto":"..","en":"..","enviado":bool}]
  motivo_humano  text,
  creada_en      timestamptz NOT NULL DEFAULT now(),
  actualizada_en timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS stock (
  id              serial PRIMARY KEY,
  anuncio_id      text REFERENCES anuncios(id),
  ficha_id        int REFERENCES fichas(id),
  titulo          text NOT NULL,
  grado           text,
  estado          text NOT NULL DEFAULT 'en_camino'
                  CHECK (estado IN ('en_camino','en_casa','arreglando','fotos','publicado','vendido','devuelto','perdido')),
  comprado_en     timestamptz NOT NULL DEFAULT now(),
  precio_compra   numeric NOT NULL,
  coste_envio     numeric NOT NULL DEFAULT 0,
  coste_arreglo   numeric NOT NULL DEFAULT 0,
  arreglo_id      text REFERENCES arreglos(id),
  minutos_reales  int,
  beneficio_estimado numeric,
  precio_publicado numeric,
  publicado_en    timestamptz,
  vendido_en      timestamptz,
  precio_venta    numeric,
  comision        numeric NOT NULL DEFAULT 0,
  envio_venta     numeric NOT NULL DEFAULT 0,
  fotos           jsonb NOT NULL DEFAULT '[]',
  notas           text
);

-- ───────────── Sistema ─────────────
-- Cola de trabajos (botones «Actualizar ahora», «Tasar», etc.)
CREATE TABLE IF NOT EXISTS tareas (
  id          bigserial PRIMARY KEY,
  tipo        text NOT NULL CHECK (tipo IN ('actualizar_ficha','actualizar_nicho','tasar','recalcular')),
  params      jsonb NOT NULL DEFAULT '{}',
  estado      text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente','en_curso','hecha','error')),
  progreso    text,
  creada_en   timestamptz NOT NULL DEFAULT now(),
  empezada_en timestamptz, terminada_en timestamptz,
  resultado   jsonb, error text
);
CREATE INDEX IF NOT EXISTS tareas_pend ON tareas (estado, creada_en);

-- Limitador compartido de peticiones por plataforma (token bucket en BD)
CREATE TABLE IF NOT EXISTS limitador (
  clave       text PRIMARY KEY,     -- 'wallapop'
  tokens      double precision NOT NULL,
  capacidad   double precision NOT NULL,
  por_segundo double precision NOT NULL,
  actualizado timestamptz NOT NULL DEFAULT now(),
  pausado_hasta timestamptz           -- freno: si la plataforma da 403/429/captcha
);

-- Latido de cada componente (lo mira el vigilante)
CREATE TABLE IF NOT EXISTS salud (
  componente   text PRIMARY KEY,    -- 'radar','seguimiento','motor','tareas','vigilante','api'
  ultimo_ok    timestamptz,
  ultimo_error timestamptz,
  error        text,
  datos        jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS avisos (
  id         bigserial PRIMARY KEY,
  tipo       text NOT NULL,         -- 'chollo','trato','vigilante','tarea','sistema'
  titulo     text NOT NULL,
  cuerpo     text,
  datos      jsonb NOT NULL DEFAULT '{}',
  creado_en  timestamptz NOT NULL DEFAULT now(),
  enviado_en timestamptz,
  leido      boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS push_tokens (
  token      text PRIMARY KEY,
  plataforma text,
  creado_en  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS asistente_mensajes (
  id           bigserial PRIMARY KEY,
  conversacion uuid NOT NULL,
  rol          text NOT NULL CHECK (rol IN ('user','assistant')),
  contenido    jsonb NOT NULL,      -- content blocks tal cual de la API (append-only)
  creado_en    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS asistente_conv ON asistente_mensajes (conversacion, id);

-- ───────────── Valores iniciales ─────────────
INSERT INTO limitador (clave, tokens, capacidad, por_segundo) VALUES
  ('wallapop', 10, 10, 0.8)   -- ~48 peticiones/min de media, ráfagas de 10
ON CONFLICT DO NOTHING;

INSERT INTO ajustes (clave, valor) VALUES
  ('nichos',            '["consolas","moviles","lego"]'),
  ('zona',              '{"lat":41.3874,"lon":2.1686,"ciudad":"Barcelona","radio_km_mano":30,"toda_espana_envio":true}'),
  ('beneficio_min',     '30'),
  ('beneficio_min_arreglo', '50'),
  ('rentabilidad_min',  '0.20'),
  ('presupuesto_mes',   '1500'),
  ('tope_articulo',     '400'),
  ('gasto_max_dia',     '500'),
  ('euro_hora',         '12'),
  ('arreglo_max_coste', '15'),
  ('arreglo_max_min',   '30'),
  ('comision_venta_pct','0'),        -- Wallapop: el comprador paga la protección; ajustar si cambia
  ('envio_medio',       '{"consolas":7,"moviles":5,"lego":7}'),
  ('perdidas_pct',      '0.08'),
  ('iva_rebu',          'true'),
  ('aviso_nota_min',    '70'),
  ('limite_botones_hora','20'),
  ('ia_activa',         'false'),     -- Haiku/Opus: requiere sí de Pau al coste + ANTHROPIC_API_KEY
  ('negociador_modo',   '"borrador"'),-- 'borrador' (no envía) | 'auto'
  ('compra_auto',       'false'),
  ('chats_nuevos_dia',  '15')
ON CONFLICT DO NOTHING;

INSERT INTO arreglos (id, nombre, nichos, coste_pieza, minutos, exito, grado_desde, grado_hasta, detecta) VALUES
  ('joystick_drift', 'Cambiar joystick con drift', '{consolas}', 8, 30, 0.90, 'D', 'B', '["drift","joystick","se mueve solo","stick"]'),
  ('limpieza_pasta', 'Limpieza a fondo + pasta térmica', '{consolas}', 5, 30, 0.95, 'C', 'B', '["ruido","ventilador","se calienta","hace ruido"]'),
  ('limpieza_estetica', 'Limpieza estética a fondo', '{consolas,moviles,lego}', 2, 20, 0.98, 'C', 'B', '["sucio","polvo","marcas"]'),
  ('cargador_cable', 'Añadir cargador/cable que falta', '{consolas,moviles}', 6, 5, 0.99, NULL, NULL, '["sin cargador","sin cable","no incluye cargador"]'),
  ('reset_fabrica', 'Restaurar de fábrica y actualizar', '{consolas,moviles}', 0, 20, 0.97, NULL, NULL, '["no se resetear","con cuenta"]'),
  ('lego_piezas', 'Completar piezas sueltas de Lego (pocas)', '{lego}', 10, 30, 0.85, 'C', 'B', '["falta alguna pieza","faltan piezas","incompleto"]')
ON CONFLICT DO NOTHING;

-- Solo las que no existan: con categoria_id NULL el UNIQUE no salta y cada `migrar` las duplicaba (12/11/2026)
INSERT INTO busquedas (nicho, keywords, cada_seg)
SELECT v.n, v.k, v.s FROM (VALUES
  ('consolas','ps5',180), ('consolas','playstation 5',180), ('consolas','nintendo switch',180),
  ('consolas','switch oled',180), ('consolas','switch 2',180), ('consolas','xbox series',180),
  ('consolas','steam deck',180), ('consolas','mando ps5 dualsense',300), ('consolas','joycon',300),
  ('consolas','ps4',300), ('consolas','nintendo 3ds',600),
  ('moviles','iphone',180), ('moviles','iphone 13',300), ('moviles','iphone 14',300), ('moviles','iphone 15',300),
  ('moviles','samsung galaxy s',300), ('moviles','ipad',300), ('moviles','pixel',600),
  ('lego','lego',180), ('lego','lego star wars',300), ('lego','lego technic',300), ('lego','lego city',600),
  ('lego','lego harry potter',600), ('lego','lego creator',600)
) AS v(n, k, s)
WHERE NOT EXISTS (SELECT 1 FROM busquedas b WHERE b.nicho = v.n AND b.keywords = v.k AND b.categoria_id IS NULL);
