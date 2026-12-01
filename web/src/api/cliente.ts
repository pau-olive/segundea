// Capa de datos: una función por endpoint del contrato.
// Con VITE_MOCK=1 todo se responde desde ./simulado (datos falsos realistas, sin red).
import type * as T from './tipos';

export const MODO_SIMULADO = import.meta.env.VITE_MOCK === '1';

const CLAVE_TOKEN = 'segundea_token';
const CLAVE_URL = 'segundea_api_url';

function leer(clave: string): string {
  try {
    return localStorage.getItem(clave) ?? '';
  } catch {
    return '';
  }
}
function escribir(clave: string, valor: string) {
  try {
    if (valor) localStorage.setItem(clave, valor);
    else localStorage.removeItem(clave);
  } catch {
    /* almacenamiento bloqueado: se queda solo en memoria */
  }
}

let tokenMemoria = leer(CLAVE_TOKEN);
let urlMemoria = leer(CLAVE_URL);

export const sesion = {
  get token() {
    return tokenMemoria;
  },
  get url() {
    return urlMemoria;
  },
  guardar(token: string, url: string) {
    tokenMemoria = token.trim();
    urlMemoria = url.trim().replace(/\/+$/, '');
    escribir(CLAVE_TOKEN, tokenMemoria);
    escribir(CLAVE_URL, urlMemoria);
  },
  salir() {
    tokenMemoria = '';
    escribir(CLAVE_TOKEN, '');
  },
  get hayToken() {
    return MODO_SIMULADO || tokenMemoria.length > 0;
  },
};

export class FalloApi extends Error {
  estado: number;
  reintentarEnSeg?: number;
  constructor(mensaje: string, estado: number, reintentarEnSeg?: number) {
    super(mensaje);
    this.estado = estado;
    this.reintentarEnSeg = reintentarEnSeg;
  }
}

/** Avisa a la app cuando el token deja de valer (401) para volver a «Entrar». */
export const alSinPermiso = new EventTarget();

type Metodo = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

async function pedir<R>(metodo: Metodo, ruta: string, cuerpo?: unknown, opciones?: { sinToken?: boolean }): Promise<R> {
  if (MODO_SIMULADO) {
    const { responder } = await import('./simulado');
    return responder(metodo, ruta, cuerpo) as Promise<R>;
  }
  const cabeceras: Record<string, string> = { Accept: 'application/json' };
  if (cuerpo !== undefined) cabeceras['Content-Type'] = 'application/json';
  if (!opciones?.sinToken && tokenMemoria) cabeceras.Authorization = `Bearer ${tokenMemoria}`;
  let r: Response;
  try {
    r = await fetch(`${urlMemoria}/api${ruta}`, {
      method: metodo,
      headers: cabeceras,
      body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
    });
  } catch {
    throw new FalloApi('No hay conexión con la API. Revisa la red o la URL en «Entrar».', 0);
  }
  let datos: unknown = null;
  const texto = await r.text();
  if (texto) {
    try {
      datos = JSON.parse(texto);
    } catch {
      datos = null;
    }
  }
  if (!r.ok) {
    const e = (datos ?? {}) as Partial<T.ErrorApi>;
    if (r.status === 401) alSinPermiso.dispatchEvent(new Event('401'));
    throw new FalloApi(
      e.error || (r.status === 401 ? 'El token no es válido.' : `La API respondió ${r.status}.`),
      r.status,
      typeof e.reintentar_en_seg === 'number' ? e.reintentar_en_seg : undefined,
    );
  }
  return datos as R;
}

function consulta(params: Record<string, string | number | boolean | undefined | null>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

const id = (x: string | number) => encodeURIComponent(String(x));

export interface FiltrosOportunidades {
  nicho?: string;
  via?: 'A' | 'B' | 'todas';
  min_beneficio?: number;
  min_rentabilidad?: number;
  max_precio?: number;
  riesgo?: string;
  envio?: boolean;
  mano?: boolean;
  estado?: string;
  orden?: 'nota' | 'beneficio' | 'rentabilidad' | 'dias' | 'recientes';
  q?: string;
  grado?: string;
  max_km?: number;
  max_dias?: number;
  fiables?: boolean;
  con_ventas?: boolean;
  con_valoraciones?: boolean;
  min_valoraciones?: number;
  min_nota_vendedor?: number;
  limit?: number;
  offset?: number;
}

export const api = {
  salud: () => pedir<T.Salud>('GET', '/salud', undefined, { sinToken: true }),
  resumen: () => pedir<T.Resumen>('GET', '/resumen'),

  oportunidades: (f: FiltrosOportunidades) =>
    pedir<T.ListaOportunidades>('GET', `/oportunidades${consulta(f as Record<string, string>)}`),
  oportunidad: (anuncioId: string) => pedir<T.DetalleOportunidad>('GET', `/oportunidades/${id(anuncioId)}`),
  accion: (anuncioId: string, accion: T.Accion, precio?: number) =>
    pedir<T.RespuestaAccion>('POST', `/oportunidades/${id(anuncioId)}/accion`, precio !== undefined ? { accion, precio } : { accion }),

  fichas: (q: string, nicho?: string, limit = 30) =>
    pedir<{ items: T.FichaResumen[] }>('GET', `/mercado/fichas${consulta({ q, nicho, limit })}`),
  medias: (grado?: string) => pedir<{ items: T.MediaNicho[]; calculado: string }>('GET', `/mercado/medias${consulta({ grado })}`),
  comparables: (fichaId: number | string, grado: string) =>
    pedir<{ items: T.Comparable[]; precio: { n_comparables: number; fuente: string | null } | null }>('GET', `/mercado/fichas/${id(fichaId)}/comparables${consulta({ grado })}`),
  ficha: (fichaId: number | string) => pedir<T.DetalleFicha>('GET', `/mercado/fichas/${id(fichaId)}`),
  ventas: (fichaId: number | string, grado?: string) =>
    pedir<{ items: T.Venta[] }>('GET', `/mercado/fichas/${id(fichaId)}/ventas${consulta({ grado })}`),

  actualizar: (tipo: 'ficha' | 'nicho', objetivo: number | string) =>
    pedir<{ tarea_id: number }>('POST', '/actualizar', { tipo, id: objetivo }),
  tasar: (texto: string, fotoBase64?: string) =>
    pedir<{ tarea_id: number }>('POST', '/tasar', fotoBase64 ? { texto, foto_base64: fotoBase64 } : { texto }),
  tarea: (tareaId: number) => pedir<T.Tarea>('GET', `/tareas/${id(tareaId)}`),
  limites: () => pedir<T.Limites>('GET', '/limites'),

  negociaciones: (estado?: string) => pedir<{ items: T.NegociacionCorta[] }>('GET', `/negociaciones${consulta({ estado })}`),
  negociacion: (nid: number | string) => pedir<T.Negociacion>('GET', `/negociaciones/${id(nid)}`),
  mensaje: (nid: number, texto: string, de: 'pau' | 'vendedor') =>
    pedir<T.Negociacion>('POST', `/negociaciones/${id(nid)}/mensaje`, { texto, de }),
  tomar: (nid: number) => pedir<T.Negociacion>('POST', `/negociaciones/${id(nid)}/tomar`, {}),
  aprobarMensaje: (nid: number) => pedir<T.Negociacion>('POST', `/negociaciones/${id(nid)}/aprobar_mensaje`, {}),
  cancelar: (nid: number) => pedir<T.Negociacion>('POST', `/negociaciones/${id(nid)}/cancelar`, {}),

  atencion: (estado?: string) => pedir<{ items: T.ConversacionVentaCorta[] }>('GET', `/atencion${consulta({ estado })}`),
  conversacionVenta: (cid: number | string) => pedir<T.ConversacionVenta>('GET', `/atencion/${id(cid)}`),
  mensajeAtencion: (cid: number, texto: string, de: 'pau' | 'comprador') =>
    pedir<T.ConversacionVenta>('POST', `/atencion/${id(cid)}/mensaje`, { texto, de }),
  aprobarAtencion: (cid: number) => pedir<T.ConversacionVenta>('POST', `/atencion/${id(cid)}/aprobar_mensaje`, {}),
  tomarAtencion: (cid: number) => pedir<T.ConversacionVenta>('POST', `/atencion/${id(cid)}/tomar`, {}),
  cerrarAtencion: (cid: number) => pedir<T.ConversacionVenta>('POST', `/atencion/${id(cid)}/cerrar`, {}),

  stock: (estado?: string) => pedir<{ items: T.Stock[] }>('GET', `/stock${consulta({ estado })}`),
  crearStock: (datos: Partial<T.Stock>) => pedir<T.Stock>('POST', '/stock', datos),
  editarStock: (sid: number, datos: Partial<T.Stock>) => pedir<T.Stock>('PATCH', `/stock/${id(sid)}`, datos),

  venta: () => pedir<{ items: T.ArticuloVenta[] }>('GET', '/venta'),
  publicar: (sid: number, datos: { precio: number; plataforma: string; url?: string }) =>
    pedir<T.Stock>('POST', `/stock/${id(sid)}/publicar`, datos),
  cambiarPrecio: (sid: number, precio: number) => pedir<T.Stock>('POST', `/stock/${id(sid)}/precio`, { precio }),
  vendido: (sid: number, datos: { precio: number; comision?: number; envio?: number; en_mano?: boolean }) =>
    pedir<T.Stock>('POST', `/stock/${id(sid)}/vendido`, datos),

  envios: (sentido?: T.SentidoEnvio, estado?: string) =>
    pedir<{ items: T.Envio[]; contadores: T.ContadoresEnvios }>('GET', `/envios${consulta({ sentido, estado })}`),
  editarEnvio: (eid: number, datos: Partial<Pick<T.Envio, 'estado' | 'transportista' | 'seguimiento' | 'coste' | 'notas'>>) =>
    pedir<T.Envio>('PATCH', `/envios/${id(eid)}`, datos),

  libro: (f: { desde?: string; hasta?: string; tipo?: 'ingreso' | 'gasto' }) =>
    pedir<{ items: T.LineaLibro[]; totales: Record<string, T.Num> }>('GET', `/contabilidad/libro${consulta(f)}`),
  trimestre: (anio: number, t: number) => pedir<T.Trimestre>('GET', `/contabilidad/trimestre${consulta({ anio, t })}`),
  anioContable: (anio: number) => pedir<T.AnioContable>('GET', `/contabilidad/anio${consulta({ anio })}`),
  gastos: async (f?: { desde?: string; hasta?: string }) => {
    const r = await pedir<T.Gasto[] | { items: T.Gasto[] }>('GET', `/contabilidad/gastos${consulta(f ?? {})}`);
    return Array.isArray(r) ? r : r.items;
  },
  crearGasto: (datos: Partial<T.Gasto> & { justificante_base64?: string; nombre_fichero?: string }) =>
    pedir<T.Gasto>('POST', '/contabilidad/gastos', datos),
  editarGasto: (gid: number, datos: Partial<T.Gasto> & { justificante_base64?: string; nombre_fichero?: string }) =>
    pedir<T.Gasto>('PATCH', `/contabilidad/gastos/${id(gid)}`, datos),
  borrarGasto: (gid: number) => pedir<unknown>('DELETE', `/contabilidad/gastos/${id(gid)}`),

  cuentas: (mes?: string) => pedir<T.Cuentas>('GET', `/cuentas${consulta({ mes })}`),

  ajustes: () => pedir<T.Ajustes>('GET', '/ajustes'),
  guardarAjustes: (cambios: T.Ajustes) => pedir<T.Ajustes>('PUT', '/ajustes', cambios),
  arreglos: async () => {
    const r = await pedir<T.Arreglo[] | { items: T.Arreglo[] }>('GET', '/arreglos');
    return Array.isArray(r) ? r : r.items;
  },
  editarArreglo: (aid: string, datos: Partial<T.Arreglo>) => pedir<T.Arreglo>('PATCH', `/arreglos/${id(aid)}`, datos),

  corregir: (c: T.NuevaCorreccion) => pedir<{ ok: boolean; correccion: T.Correccion }>('POST', '/correcciones', c),
  correcciones: (f?: { tipo?: string; anuncio_id?: string; ficha_id?: number; deshechas?: boolean; limit?: number }) =>
    pedir<{ total: number; items: T.Correccion[] }>('GET', `/correcciones${consulta({ ...f })}`),
  deshacerCorreccion: (cid: number) => pedir<{ ok: boolean }>('DELETE', `/correcciones/${id(cid)}`),

  avisos: () => pedir<{ items: T.Aviso[] }>('GET', '/avisos'),
  avisoLeido: (aid: number) => pedir<unknown>('POST', `/avisos/${id(aid)}/leido`, {}),

  historialAsistente: (conv: string) => pedir<{ mensajes: T.MensajeAsistente[] }>('GET', `/asistente/${id(conv)}`),
};

/**
 * Chat del asistente: POST con respuesta SSE (text/event-stream).
 * Llama a `alEvento` con cada evento del contrato hasta «fin» o «error».
 */
export async function hablarAsistente(
  cuerpo: { conversacion?: string; mensaje: string; foto_base64?: string },
  alEvento: (e: T.EventoAsistente) => void,
  senal?: AbortSignal,
): Promise<void> {
  if (MODO_SIMULADO) {
    const { asistenteSimulado } = await import('./simulado');
    return asistenteSimulado(cuerpo, alEvento, senal);
  }
  let r: Response;
  try {
    r = await fetch(`${urlMemoria}/api/asistente`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        Authorization: `Bearer ${tokenMemoria}`,
      },
      body: JSON.stringify(cuerpo),
      signal: senal,
    });
  } catch (e) {
    if ((e as Error).name === 'AbortError') return;
    alEvento({ tipo: 'error', error: 'No hay conexión con la API.' });
    return;
  }
  if (!r.ok || !r.body) {
    let msg = `La API respondió ${r.status}.`;
    try {
      const j = await r.json();
      if (j?.error) msg = j.error;
    } catch {
      /* sin cuerpo */
    }
    if (r.status === 401) alSinPermiso.dispatchEvent(new Event('401'));
    alEvento({ tipo: 'error', error: msg });
    return;
  }
  const lector = r.body.getReader();
  const decod = new TextDecoder();
  let resto = '';
  try {
    for (;;) {
      const { value, done } = await lector.read();
      if (done) break;
      resto += decod.decode(value, { stream: true });
      // Los eventos SSE se separan con una línea en blanco.
      let corte: number;
      while ((corte = resto.search(/\r?\n\r?\n/)) >= 0) {
        const bloque = resto.slice(0, corte);
        resto = resto.slice(corte).replace(/^\r?\n\r?\n/, '');
        const datos = bloque
          .split(/\r?\n/)
          .filter((l) => l.startsWith('data:'))
          .map((l) => l.slice(5).replace(/^ /, ''))
          .join('\n');
        if (!datos) continue;
        try {
          alEvento(JSON.parse(datos) as T.EventoAsistente);
        } catch {
          /* línea que no es JSON: se ignora */
        }
      }
    }
  } catch (e) {
    if ((e as Error).name !== 'AbortError') alEvento({ tipo: 'error', error: 'Se cortó la conexión con el asistente.' });
  }
}

/**
 * Descarga un fichero protegido con token (justificantes, exportación) y lo devuelve como Blob.
 * `ruta` va sin el prefijo /api.
 */
export async function descargar(ruta: string, nombrePorDefecto: string): Promise<{ blob: Blob; nombre: string }> {
  if (MODO_SIMULADO) {
    const { descargaSimulada } = await import('./simulado');
    return descargaSimulada(ruta, nombrePorDefecto);
  }
  let r: Response;
  try {
    r = await fetch(`${urlMemoria}/api${ruta}`, { headers: { Authorization: `Bearer ${tokenMemoria}` } });
  } catch {
    throw new FalloApi('No hay conexión con la API.', 0);
  }
  if (!r.ok) {
    let msg = `La API respondió ${r.status}.`;
    try {
      const j = await r.json();
      if (j?.error) msg = j.error;
    } catch {
      /* sin cuerpo */
    }
    if (r.status === 401) alSinPermiso.dispatchEvent(new Event('401'));
    throw new FalloApi(msg, r.status);
  }
  const cd = r.headers.get('Content-Disposition') ?? '';
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  return { blob: await r.blob(), nombre: m ? decodeURIComponent(m[1]) : nombrePorDefecto };
}

/** Guarda un Blob como fichero en el dispositivo. */
export function guardarFichero(blob: Blob, nombre: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = nombre;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Ruta de un justificante para pedirlo a la API. */
export const rutaJustificante = (ruta: string) => `/contabilidad/justificante/${ruta.split('/').map(encodeURIComponent).join('/')}`;
