// Formato en español (es-ES) y hora de España.
import type { Num } from '../api/tipos';

export const ZONA = 'Europe/Madrid';

export function num(x: Num): number | null {
  if (x === null || x === undefined || x === '') return null;
  const n = typeof x === 'number' ? x : Number(x);
  return Number.isFinite(n) ? n : null;
}

const fEuro0 = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0, minimumFractionDigits: 0 });
const fEuro2 = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', maximumFractionDigits: 2, minimumFractionDigits: 2 });
const fNum1 = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 1 });

/** 315 € · con `decimales` muestra 4,60 € */
export function euros(x: Num, decimales = false): string {
  const n = num(x);
  if (n === null) return '—';
  if (decimales || (Math.abs(n) < 20 && !Number.isInteger(n))) return fEuro2.format(n);
  return fEuro0.format(Math.round(n));
}

/** +48 € / −12 € */
export function eurosSigno(x: Num): string {
  const n = num(x);
  if (n === null) return '—';
  const s = euros(Math.abs(n));
  return n > 0 ? `+${s}` : n < 0 ? `−${s}` : s;
}

export function pct(x: Num, decimales = 0): string {
  const n = num(x);
  if (n === null) return '—';
  return `${(n * 100).toLocaleString('es-ES', { maximumFractionDigits: decimales, minimumFractionDigits: decimales })} %`;
}

export function pctSigno(x: Num): string {
  const n = num(x);
  if (n === null) return '—';
  const v = Math.round(n * 1000) / 10;
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toLocaleString('es-ES')} %`;
}

export function n1(x: Num): string {
  const n = num(x);
  return n === null ? '—' : fNum1.format(n);
}

export function dias(x: Num): string {
  const n = num(x);
  if (n === null) return '—';
  if (n < 1) return 'menos de 1 día';
  const r = Math.round(n);
  return `${r} ${r === 1 ? 'día' : 'días'}`;
}

/** «hace 3 min», «hace 2 h», «ayer», «hace 5 días» */
export function haceCuanto(iso: string | null | undefined, ahora = Date.now()): string {
  if (!iso) return 'nunca';
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return '—';
  return haceSeg(Math.max(0, (ahora - t) / 1000));
}

export function haceSeg(seg: Num): string {
  const s = num(seg);
  if (s === null) return '—';
  if (s < 45) return 'ahora mismo';
  const m = Math.round(s / 60);
  if (m < 60) return `hace ${m} min`;
  const h = Math.round(s / 3600);
  if (h < 24) return `hace ${h} h`;
  const d = Math.round(s / 86400);
  if (d === 1) return 'ayer';
  return `hace ${d} días`;
}

export function duracion(seg: number): string {
  if (seg < 60) return `${Math.ceil(seg)} s`;
  const m = Math.ceil(seg / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min`;
}

const fFecha = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, day: 'numeric', month: 'short' });
const fFechaHora = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const fHora = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, hour: '2-digit', minute: '2-digit' });
const fMes = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, month: 'long', year: 'numeric' });
const fMesCorto = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, month: 'short' });

export const fecha = (iso: string | null | undefined) => (iso ? fFecha.format(new Date(iso)) : '—');
export const fechaHora = (iso: string | null | undefined) => (iso ? fFechaHora.format(new Date(iso)) : '—');
export const hora = (iso: string | null | undefined) => (iso ? fHora.format(new Date(iso)) : '');
/** '2026-11' → 'Noviembre de 2026' */
export const nombreMes = (ym: string) => mayuscula(fMes.format(new Date(`${ym}-15T12:00:00Z`)));
export const mayuscula = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const mesCorto = (ym: string) => fMesCorto.format(new Date(`${ym}-15T12:00:00Z`)).replace('.', '');

export function mesActual(): string {
  const p = new Intl.DateTimeFormat('en-CA', { timeZone: ZONA, year: 'numeric', month: '2-digit' }).format(new Date());
  return p.slice(0, 7);
}

// Nombres legibles
export const NICHOS: Record<string, string> = { consolas: 'Consolas', moviles: 'Móviles', lego: 'Lego' };
export const nombreNicho = (n: string | null | undefined) => (n ? NICHOS[n] ?? n.charAt(0).toUpperCase() + n.slice(1) : '—');

export const GRADOS: Record<string, string> = {
  A: 'Como nuevo',
  B: 'Buen estado',
  C: 'Uso visible',
  D: 'Con fallo arreglable',
  '*': 'Todos (ajustado)',
};

const BANDERAS: Record<string, string> = {
  bajada_precio: 'Ha bajado de precio',
  vendedor_nuevo: 'Vendedor nuevo',
  pocas_fotos: 'Pocas fotos',
  lejos_sin_envio: 'Lejos y sin envío',
  demasiado_bueno: 'Demasiado bueno: revísalo',
  revisar_descripcion: 'Revisa la descripción',
  fuera_peninsula: 'Fuera de la península',
  republicado: 'Republicado',
  precio_negociable: 'Acepta ofertas',
  urgente: 'Vende con prisa',
  factura: 'Con factura',
  caja_original: 'Caja original',
  confianza_baja: 'Pocos comparables',
  arreglo_no_sabes: 'Arreglo que no sabes hacer',
  lejos: 'Lejos',
  precio_sospechoso: 'Precio sospechoso',
  sin_envio: 'Sin envío',
  vendedor_sin_valoraciones: 'Vendedor sin valoraciones',
  vendedor_pocas_valoraciones: 'Vendedor con pocas valoraciones',
  vendedor_denunciado: 'Vendedor con denuncias',
  vendedor_sin_datos: 'Reputación del vendedor sin mirar',
  sin_ventas_reales: 'Sin ventas reales',
  sospecha_estafa: 'Sospecha de estafa',
  cuenta_reciente: 'Cuenta recién creada',
};
export const nombreBandera = (b: string) => BANDERAS[b] ?? b.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
/** Banderas que restan (se pintan en rojo). */
export const banderaMala = (b: string) => ['confianza_baja', 'arreglo_no_sabes', 'pocas_fotos', 'lejos_sin_envio', 'republicado', 'vendedor_nuevo', 'lejos', 'sin_envio', 'precio_sospechoso',
  'vendedor_sin_valoraciones', 'vendedor_pocas_valoraciones', 'vendedor_denunciado', 'sospecha_estafa', 'cuenta_reciente'].includes(b);

/** Reputación del vendedor en una línea: «4,8 · 23 valoraciones · 15 ventas» o «Vendedor sin valoraciones». */
export function textoVendedor(v: { valoraciones: number; nota: unknown; vendidos: number } | null | undefined): string {
  if (!v) return 'Reputación del vendedor aún sin mirar';
  if (!v.valoraciones && !v.vendidos) return 'Vendedor sin valoraciones';
  const nota = Number(v.nota ?? 0).toLocaleString('es-ES', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const partes = [v.valoraciones ? `${nota}` : null, `${v.valoraciones} ${v.valoraciones === 1 ? 'valoración' : 'valoraciones'}`,
    `${v.vendidos} ${v.vendidos === 1 ? 'venta' : 'ventas'}`];
  return partes.filter(Boolean).join(' · ');
}
/** true si la reputación es mala (sin valoraciones ni ventas): se pinta en rojo. */
export const vendedorDudoso = (v: { valoraciones: number; vendidos: number } | null | undefined) => !!v && !v.valoraciones && !v.vendidos;

export const MOTIVOS_VENTA: Record<string, string> = {
  vendido: 'Marcado como vendido',
  reservado_desaparecido: 'Reservado y luego retirado',
  bajada_desaparecido: 'Bajó de precio y desapareció',
  rapido: 'Desapareció muy rápido',
  viejo: 'Retirado tras mucho tiempo',
  desaparecido: 'Desapareció sin más',
  propia: 'Venta tuya (dato seguro)',
  pau: 'Precio corregido por ti',
  falsa_pau: 'No fue venta (lo corregiste)',
};

export const ESTADOS_NEG: Record<string, string> = {
  preparada: 'Preparada',
  preguntando: 'Preguntando',
  ofertado: 'Oferta enviada',
  contraoferta: 'Contraoferta',
  cerrada: 'Cerrada',
  perdida: 'Perdida',
  humano: 'La llevas tú',
  cancelada: 'Cancelada',
};

export const ESTADOS_STOCK: Record<string, string> = {
  en_camino: 'En camino',
  en_casa: 'En casa',
  arreglando: 'Arreglando',
  fotos: 'Fotos',
  publicado: 'Publicado',
  vendido: 'Vendido',
  devuelto: 'Devuelto',
  perdido: 'Perdido',
};

/** Ventas al mes con su procedencia: «≈ 26» si es aproximada (anuncios nuevos/día), la cifra a secas si son reales. */
export function ventasMes(m: { ventas_mes: Num; fuente_ventas?: 'reales' | 'estimadas' | null } | null | undefined): string {
  if (!m) return '—';
  const v = n1(m.ventas_mes);
  return m.fuente_ventas === 'estimadas' && v !== '—' ? `≈ ${v}` : v;
}

/** Texto de apoyo para las ventas aproximadas: de dónde salen y con qué confianza. */
export function notaVentas(m: { fuente_ventas?: 'reales' | 'estimadas' | null; ventas_aprox?: { n_nuevos: number; confianza: string | null } | null } | null | undefined): string | null {
  if (!m || m.fuente_ventas !== 'estimadas') return null;
  const a = m.ventas_aprox;
  return `aprox. por anuncios nuevos/día${a?.confianza ? `, confianza ${a.confianza}` : ''}${a ? ` (${a.n_nuevos} nuevos)` : ''}`;
}
