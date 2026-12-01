// Tipos de la API de Segundea, según CONTRATO.md.
// Los «numeric» de Postgres pueden llegar como número o como texto: por eso Num.
export type Num = number | string | null | undefined;
export type Grado = 'A' | 'B' | 'C' | 'D';
export type Via = 'A' | 'B';
export type Riesgo = 'bajo' | 'medio' | 'alto';
export type Confianza = 'alta' | 'media' | 'baja';

export interface ErrorApi {
  error: string;
  reintentar_en_seg?: number;
}

export interface Componente {
  componente: string;
  ultimo_ok: string | null;
  ultimo_error: string | null;
  error: string | null;
  retraso_seg: Num;
}
export interface Salud {
  ok: boolean;
  componentes: Componente[];
  actualizado_hace_seg: Num;
}

export interface Resumen {
  mes: { beneficio: Num; vendidos: Num; invertido: Num };
  capital: { en_stock: Num; disponible: Num };
  hoy: { oportunidades: Num; nuevas: Num; anuncios_nuevos: Num };
  negociaciones_activas: Num;
  avisos_sin_leer: Num;
  envios?: ContadoresEnvios | null;
  a_la_venta?: { n: Num; valor: Num } | null;
  ultima_actualizacion: string | null;
}

export interface PuntoCurva {
  precio: Num;
  dias: Num;
  p14: Num;
}

export interface Estimacion {
  precio: Num;
  rango: [Num, Num] | null;
  rapido: Num;
  maximo: Num;
  confianza: Confianza | null;
  n_comparables: Num;
  ventas_mes: Num;
  /** 'estimadas' = aproximación por anuncios nuevos/día (aún sin historial suficiente); 'reales' = ventas detectadas */
  fuente_ventas?: 'reales' | 'estimadas' | null;
  ventas_aprox?: { n_nuevos: number; tasa_venta: number; fuente_tasa: string; confianza: Confianza | null } | null;
  dias_mediana: Num;
  tendencia: Num;
  curva?: PuntoCurva[] | null;
  ajustes_aplicados?: Record<string, Num> | null;
  comparables?: string[] | null;
  /** 'manual' = precio puesto por Pau (corrección, caduca a los 30 días) */
  fuente?: string | null;
  manual?: { correccion_id: number; precio: number; hasta: string | null; motivo: string | null; precio_calculado: Num } | null;
}

export interface Via_Desglose {
  precio_venta: Num;
  compra: Num;
  envio_compra: Num;
  envio_venta: Num;
  comision: Num;
  material: Num;
  pieza: Num;
  horas: Num;
  coste_horas: Num;
  riesgo: Num;
  iva_rebu: Num;
  perdidas: Num;
  beneficio: Num;
  rentabilidad: Num;
  dias_venta: Num;
  prob_14d: Num;
  arreglo_id?: string | null;
  exito?: Num;
  [otra: string]: unknown;
}

export interface Desglose {
  A?: Via_Desglose | null;
  B?: Via_Desglose | null;
  elegida?: Via;
  precio_ref?: Estimacion | null;
}

export type EstadoOportunidad =
  | 'nueva' | 'vista' | 'negociando' | 'aprobada' | 'comprada' | 'descartada' | 'caducada';

export interface Vendedor {
  valoraciones: number;
  nota: Num;
  vendidos: number;
  denuncias?: number;
  actualizado_en?: string | null;
}

export interface Oportunidad {
  anuncio_id: string;
  ficha_id?: number | null;
  calculada_en: string;
  via: Via;
  arreglo_id: string | null;
  precio_compra: Num;
  precio_venta: Num;
  costes: Num;
  beneficio: Num;
  rentabilidad: Num;
  dias_venta: Num;
  prob_14d: Num;
  riesgo: Riesgo;
  banderas: string[];
  nota: Num;
  apertura: Num;
  maximo: Num;
  desglose: Desglose;
  estado: EstadoOportunidad;
  avisada_en: string | null;
  titulo: string;
  foto: string | null;
  url: string | null;
  nicho: string | null;
  ficha_nombre: string | null;
  grado: Grado | null;
  ciudad: string | null;
  envio: boolean | null;
  publicado_en: string | null;
  distancia_km: Num;
  /** Reputación del vendedor en Wallapop (null = aún sin datos). */
  vendedor?: Vendedor | null;
  /** Estado del anuncio en Wallapop: activo, reservado, vendido, desaparecido… */
  estado_anuncio?: string | null;
  /** Puede venir ya en la lista; si no, se pide el detalle. */
  ofertas?: Ofertas | null;
}

export interface AnuncioCorto {
  id: string;
  titulo: string;
  precio: Num;
  foto: string | null;
  url: string | null;
  estado: string;
  grado: Grado | null;
  ciudad: string | null;
  publicado_en: string | null;
}

export interface Anuncio extends AnuncioCorto {
  plataforma?: string;
  nicho?: string | null;
  descripcion?: string | null;
  precio_inicial?: Num;
  envio?: boolean | null;
  condicion?: string | null;
  imagenes?: string[];
  vistas?: Num;
  favoritos?: Num;
  conversaciones?: Num;
  extras?: Record<string, unknown>;
  problemas?: string[];
  arreglable?: string[];
  ficha_id?: number | null;
  primera_vez?: string | null;
  /** 'reglas' | 'haiku' | 'pau' (corregido a mano) | 'aprendido:<id>' (por parecido con una corrección) */
  normalizado_por?: string | null;
  [otra: string]: unknown;
}

/** Cantidad propia de cada anuncio para ofertar (ampliación 9/11). */
export interface Ofertas {
  sugerida: Num;
  escalera: Num[];
  maximo: Num;
  pedido: Num;
}

export interface DetalleOportunidad extends Oportunidad {
  ofertas?: Ofertas | null;
  /** Si hay negociación con precio acordado, la API puede mandarlo. */
  precio_acordado?: Num;
  anuncio: Anuncio;
  mercado: Estimacion | null;
  comparables: AnuncioCorto[];
  /** false si el anuncio ya no está a la venta (vendido, borrado…). */
  disponible?: boolean;
  /** Qué pasó al revisar el anuncio al abrir el detalle: revisado, no_existe, sin_turno, error o null. */
  revision_al_abrir?: string | null;
}

export interface ListaOportunidades {
  total: number;
  items: Oportunidad[];
}

export type Accion = 'comprar' | 'negociar' | 'ofertar' | 'descartar';
export interface RespuestaAccion {
  ok: boolean;
  estado: string;
  negociacion_id?: number | null;
  stock_id?: number | null;
}

export interface ResumenGrado {
  precio: Num;
  ventas_mes: Num;
  /** 'estimadas' = aproximación por anuncios nuevos/día (aún sin historial suficiente); 'reales' = ventas detectadas */
  fuente_ventas?: 'reales' | 'estimadas' | null;
  ventas_aprox?: { n_nuevos: number; tasa_venta: number; fuente_tasa: string; confianza: Confianza | null } | null;
  dias_mediana: Num;
  confianza: Confianza | null;
  activos: Num;
}
export interface FichaResumen {
  id: number;
  nombre: string;
  nicho: string;
  clave: string;
  grados: Partial<Record<Grado, ResumenGrado>>;
}

export interface Ficha {
  id: number;
  clave: string;
  nicho: string;
  marca?: string | null;
  modelo?: string;
  variante?: string | null;
  nombre: string;
  atributos?: Record<string, unknown>;
}

export interface PuntoSerie {
  fecha: string;
  grado: string;
  mediana: Num;
  ventas_mes: Num;
  activos: Num;
}

export interface DetalleFicha {
  ficha: Ficha;
  grados: Partial<Record<Grado | '*', Estimacion>>;
  serie: PuntoSerie[];
  activos: AnuncioCorto[];
}

export interface Venta {
  anuncio_id: string;
  titulo: string;
  precio: Num;
  peso: Num;
  motivo: string;
  dias: Num;
  fecha: string;
  url: string | null;
  foto: string | null;
  grado?: Grado | null;
  propia?: boolean;
}

export interface Tarea {
  id: number;
  tipo: string;
  estado: 'pendiente' | 'en_curso' | 'hecha' | 'error';
  progreso: string | null;
  resultado: Record<string, unknown> | null;
  error: string | null;
}

export interface Limites {
  botones: { usados_hora: Num; limite_hora: Num };
  wallapop: { tokens: Num; pausado_hasta: string | null };
}

export type EstadoNegociacion =
  | 'preparada' | 'preguntando' | 'ofertado' | 'contraoferta' | 'cerrada' | 'perdida' | 'humano' | 'cancelada';

export interface MensajeNegociacion {
  de: 'bot' | 'vendedor' | 'pau';
  texto: string;
  en: string | null;
  enviado: boolean;
  aprobado?: boolean;
  obsoleto?: boolean;
  programado_para?: string | null;
}

export interface NegociacionCorta {
  id: number;
  anuncio_id: string;
  titulo: string;
  foto: string | null;
  estado: EstadoNegociacion;
  modo: 'borrador' | 'auto';
  apertura: Num;
  maximo: Num;
  precio_actual: Num;
  precio_acordado?: Num;
  /** La API manda el último mensaje entero ({de, texto, …}); se admite también texto. */
  ultimo_mensaje: string | MensajeNegociacion | null;
  motivo_humano?: string | null;
  actualizada_en: string;
}

export interface Negociacion {
  id: number;
  anuncio_id: string;
  estado: EstadoNegociacion;
  modo: 'borrador' | 'auto';
  apertura: Num;
  maximo: Num;
  precio_actual: Num;
  precio_acordado: Num;
  mensajes: MensajeNegociacion[];
  motivo_humano: string | null;
  creada_en: string;
  actualizada_en: string;
  anuncio?: Anuncio | null;
}

export type EstadoStock =
  | 'en_camino' | 'en_casa' | 'arreglando' | 'fotos' | 'publicado' | 'vendido' | 'devuelto' | 'perdido';

export interface Stock {
  id: number;
  anuncio_id: string | null;
  ficha_id: number | null;
  titulo: string;
  grado: Grado | null;
  estado: EstadoStock;
  comprado_en: string;
  precio_compra: Num;
  coste_envio: Num;
  coste_arreglo: Num;
  arreglo_id: string | null;
  minutos_reales: Num;
  beneficio_estimado: Num;
  precio_publicado: Num;
  publicado_en: string | null;
  vendido_en: string | null;
  precio_venta: Num;
  comision: Num;
  envio_venta: Num;
  fotos: string[];
  notas: string | null;
  plataformas?: PlataformaPublicada[];
  precio_sugerido?: Num;
  bajadas?: { precio: Num; en?: string; antes?: Num }[];
}

export interface PlataformaPublicada {
  plataforma: string;
  url?: string | null;
  item_id?: string | null;
  precio?: Num;
  desde?: string | null;
}

export interface Recomendacion {
  accion: 'mantener' | 'bajar' | 'subir';
  precio: Num;
  motivo: string;
}

export interface ArticuloVenta extends Stock {
  foto: string | null;
  dias_publicado: Num;
  precio_rapido: Num;
  vistas: Num;
  favoritos: Num;
  conversaciones: Num;
  recomendacion: Recomendacion | null;
  beneficio_si_vende: Num;
  /** El que deja el beneficio neto mínimo del nicho sobre lo que costó. */
  precio_minimo?: Num;
  coste_total?: Num;
  ficha_nombre?: string | null;
}

export type SentidoEnvio = 'entrada' | 'salida';
export type EstadoEnvio = 'pendiente' | 'preparando' | 'enviado' | 'en_transito' | 'entregado' | 'confirmado' | 'incidencia' | 'devuelto';

export interface Envio {
  id: number;
  stock_id: number;
  sentido: SentidoEnvio;
  estado: EstadoEnvio;
  transportista: string | null;
  seguimiento: string | null;
  coste: Num;
  plazo_envio: string | null;
  creado_en: string;
  enviado_en: string | null;
  entregado_en: string | null;
  confirmado_en: string | null;
  notas: string | null;
  titulo: string;
  foto: string | null;
  precio: Num;
  contraparte_ciudad: string | null;
}

export interface ContadoresEnvios {
  por_enviar: Num;
  en_camino_a_mi: Num;
  incidencias: Num;
  sin_confirmar: Num;
}

export interface FilaNicho {
  nicho: string;
  vendidos?: Num;
  ingresos?: Num;
  costes?: Num;
  beneficio?: Num;
  beneficio_estimado?: Num;
  acierto_pct?: Num;
}
export interface FilaMes {
  mes: string;
  vendidos?: Num;
  ingresos?: Num;
  beneficio?: Num;
  beneficio_estimado?: Num;
  iva_rebu?: Num;
}
export interface Cuentas {
  mes: string;
  vendidos: Num;
  ingresos: Num;
  costes: Num;
  iva_rebu: Num;
  beneficio: Num;
  beneficio_estimado: Num;
  acierto_pct: Num;
  por_nicho: FilaNicho[];
  por_mes: FilaMes[];
}

export type Ajustes = Record<string, unknown>;

export interface Arreglo {
  id: string;
  nombre: string;
  nichos: string[];
  coste_pieza: Num;
  minutos: Num;
  exito: Num;
  grado_desde: Grado | null;
  grado_hasta: Grado | null;
  detecta: string[];
  activo: boolean;
  se_hacer: boolean;
}

export interface Aviso {
  id: number;
  tipo: string;
  titulo: string;
  cuerpo: string | null;
  datos: Record<string, unknown>;
  creado_en: string;
  enviado_en: string | null;
  leido: boolean;
}

export type EventoAsistente =
  | { tipo: 'texto'; delta: string }
  | { tipo: 'herramienta'; nombre: string }
  | { tipo: 'fin'; conversacion: string }
  | { tipo: 'error'; error: string };

export interface MensajeAsistente {
  rol: 'user' | 'assistant';
  texto: string;
  creado_en: string;
}

// ───────── Contabilidad (ampliación 9/11 b) ─────────
export type CategoriaGasto = 'material' | 'envios' | 'herramientas' | 'cuota_autonomo' | 'gestoria' | 'ia_software' | 'transporte' | 'otros';

export interface Gasto {
  id: number;
  fecha: string; // AAAA-MM-DD
  concepto: string;
  categoria: CategoriaGasto;
  importe: Num;
  iva_soportado: Num;
  deducible: boolean;
  stock_id: number | null;
  proveedor: string | null;
  justificante: string | null;
  notas: string | null;
  creado_en?: string;
}

export interface LineaLibro {
  fecha: string;
  tipo: 'ingreso' | 'gasto';
  concepto: string;
  categoria: string | null;
  importe: Num;
  iva: Num;
  base: Num;
  stock_id: number | null;
  gasto_id: number | null;
  justificante: string | null;
}

export interface OperacionRebu {
  fecha?: string;
  concepto?: string;
  titulo?: string;
  stock_id?: number | null;
  precio_venta?: Num;
  precio_compra?: Num;
  costes?: Num;
  margen?: Num;
  iva?: Num;
  [otra: string]: unknown;
}

export interface Trimestre {
  anio: number;
  t: number;
  ingresos: Num;
  compras: Num;
  gastos: Num;
  margen_rebu: Num;
  iva_rebu: Num;
  iva_soportado: Num;
  m303: { resultado: Num; [k: string]: unknown };
  m130: { rendimiento_acumulado: Num; pago: Num; [k: string]: unknown };
  operaciones: OperacionRebu[];
  plazo: string | null;
  plazo_efectivo?: string | null;
  n_ventas?: Num;
  consumo_existencias?: Num;
}

export interface Dac7 {
  plataforma: string;
  ventas: Num;
  importe: Num;
}

export interface AnioContable {
  anio: number;
  trimestres: Trimestre[];
  total: Partial<Trimestre> & Record<string, unknown>;
  dac7: Dac7[];
}

// ───────── Atención a compradores («Chats» → «Vendo») ─────────
export type EstadoAtencion = 'abierta' | 'oferta' | 'acordada' | 'vendida' | 'humano' | 'cerrada';

export interface MensajeAtencion {
  de: 'bot' | 'comprador' | 'pau';
  texto: string;
  en?: string | null;
  enviado?: boolean;
  aprobado?: boolean;
  obsoleto?: boolean;
  programado_para?: string | null;
  accion?: string | null;
  precio?: Num;
}

export interface ConversacionVentaCorta {
  id: number;
  stock_id: number;
  plataforma: string;
  conversacion_id: string;
  comprador: string | null;
  estado: EstadoAtencion;
  titulo: string;
  foto: string | null;
  precio_publicado: Num;
  precio_ofrecido: Num;
  precio_actual?: Num;
  precio_acordado: Num;
  ultimo_mensaje: MensajeAtencion | string | null;
  motivo_humano: string | null;
  programado_para: string | null;
  pendiente_aprobar?: boolean;
  creada_en: string;
  actualizada_en: string;
}

export interface ConversacionVenta extends Omit<ConversacionVentaCorta, 'ultimo_mensaje' | 'titulo' | 'foto' | 'precio_publicado' | 'pendiente_aprobar'> {
  mensajes: MensajeAtencion[];
  datos?: Record<string, unknown>;
  stock: {
    id: number;
    titulo: string;
    grado: Grado | null;
    estado: string;
    precio_publicado: Num;
    plataformas?: PlataformaPublicada[];
    ficha_id?: number | null;
    ficha_nombre?: string | null;
    foto: string | null;
  } | null;
  propuesta?: { texto?: string; accion?: string; precio?: Num } | null;
}

export interface MediaNicho {
  nicho: string;
  fichas: number;
  media: number | null;
  mediana: number | null;
  minimo: number | null;
  maximo: number | null;
  activos: number;
  actualizado: string | null;
  media_hace_7d: number | null;
  variacion_7d: number | null;
}

export interface Comparable {
  id: string; titulo: string | null; precio: number; grado: string | null; url?: string | null;
  ciudad?: string | null; tipo: string; precio_venta?: number | null; fecha_venta?: string | null; publicado_en?: string | null;
}

// ───── Correcciones de Pau (el sistema aprende de ellas) ─────
export type TipoCorreccion = 'ficha' | 'grado' | 'problema' | 'venta_falsa' | 'precio_venta' | 'precio_ficha' | 'chollo_falso';

export interface NuevaCorreccion {
  tipo: TipoCorreccion;
  anuncio_id?: string | null;
  valor?: Record<string, unknown>;
  motivo?: string | null;
}

export interface Correccion {
  id: number;
  quien: string;
  creada_en: string;
  anuncio_id: string | null;
  tipo: TipoCorreccion;
  valor: { ficha_id?: number; nombre?: string; grado?: string; problema?: string; precio?: number } & Record<string, unknown>;
  motivo: string | null;
  aplicada: boolean;
  deshecha_en: string | null;
  titulo: string | null;
  foto: string | null;
  url: string | null;
  precio: Num;
  ficha_id: number | null;
  ficha_nombre: string | null;
  grado: string | null;
  caduca_en: string | null;
  caducada: boolean;
  /** anuncios nuevos a los que se aplicó por parecido */
  aprendidos: number;
}
