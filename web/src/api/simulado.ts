// Modo simulado (VITE_MOCK=1): responde como la API con datos falsos pero creíbles
// de consolas, móviles y Lego. Guarda el estado en memoria para que los botones hagan algo.
import type * as T from './tipos';
import { FalloApi } from './cliente';

// ───────── utilidades ─────────
let semilla = 20261108;
function azar() {
  semilla = (semilla * 1664525 + 1013904223) % 4294967296;
  return semilla / 4294967296;
}
const entre = (a: number, b: number) => a + azar() * (b - a);
const entero = (a: number, b: number) => Math.round(entre(a, b));
const elige = <X,>(xs: X[]): X => xs[Math.floor(azar() * xs.length)];
const r2 = (x: number) => Math.round(x * 100) / 100;
const AHORA = Date.now();
const haceMin = (m: number) => new Date(AHORA - m * 60_000).toISOString();
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ───────── catálogo ─────────
interface FichaSim {
  id: number;
  clave: string;
  nicho: string;
  marca: string;
  modelo: string;
  variante: string | null;
  nombre: string;
  base: number; // precio grado B
  ventas: number; // ventas/mes grado B
  tend: number;
  titulos: string[];
}

const FICHAS: FichaSim[] = [
  { id: 1, clave: 'consolas|sony|ps5|digital', nicho: 'consolas', marca: 'Sony', modelo: 'PS5', variante: 'digital', nombre: 'PS5 Digital', base: 315, ventas: 21.4, tend: -0.02, titulos: ['PS5 digital con mando', 'Playstation 5 Digital Edition', 'PS5 digital poco uso + 2 mandos'] },
  { id: 2, clave: 'consolas|sony|ps5|estandar', nicho: 'consolas', marca: 'Sony', modelo: 'PS5', variante: 'estandar', nombre: 'PS5 Estándar (lector)', base: 365, ventas: 18.2, tend: -0.03, titulos: ['PS5 con lector de discos', 'Playstation 5 lector + juegos', 'PS5 estándar caja y factura'] },
  { id: 3, clave: 'consolas|nintendo|switch-oled', nicho: 'consolas', marca: 'Nintendo', modelo: 'Switch OLED', variante: null, nombre: 'Nintendo Switch OLED', base: 225, ventas: 26.0, tend: 0.01, titulos: ['Nintendo Switch OLED blanca', 'Switch OLED con funda', 'Switch oled joycon drift'] },
  { id: 4, clave: 'consolas|nintendo|switch-lite', nicho: 'consolas', marca: 'Nintendo', modelo: 'Switch Lite', variante: null, nombre: 'Nintendo Switch Lite', base: 115, ventas: 31.5, tend: -0.04, titulos: ['Switch Lite turquesa', 'Nintendo Switch Lite + Pokémon', 'Switch lite gris con cargador'] },
  { id: 5, clave: 'consolas|valve|steam-deck-oled|512', nicho: 'consolas', marca: 'Valve', modelo: 'Steam Deck OLED', variante: '512gb', nombre: 'Steam Deck OLED 512 GB', base: 455, ventas: 6.8, tend: 0.03, titulos: ['Steam Deck OLED 512', 'Steam deck oled con funda oficial'] },
  { id: 6, clave: 'consolas|microsoft|xbox-series-s', nicho: 'consolas', marca: 'Microsoft', modelo: 'Xbox Series S', variante: '512gb', nombre: 'Xbox Series S 512 GB', base: 175, ventas: 14.3, tend: -0.05, titulos: ['Xbox Series S como nueva', 'Xbox series s + mando', 'Xbox Series S hace ruido'] },
  { id: 7, clave: 'consolas|sony|dualsense', nicho: 'consolas', marca: 'Sony', modelo: 'DualSense', variante: null, nombre: 'Mando DualSense', base: 38, ventas: 44.0, tend: 0.0, titulos: ['Mando PS5 dualsense drift', 'DualSense blanco original', 'Mando ps5 joystick se mueve solo'] },
  { id: 8, clave: 'moviles|apple|iphone-13|128gb', nicho: 'moviles', marca: 'Apple', modelo: 'iPhone 13', variante: '128gb', nombre: 'iPhone 13 128 GB', base: 330, ventas: 38.2, tend: -0.03, titulos: ['iPhone 13 128gb batería 88%', 'iPhone 13 medianoche libre', 'iphone 13 128 sin cargador'] },
  { id: 9, clave: 'moviles|apple|iphone-14-pro|256gb', nicho: 'moviles', marca: 'Apple', modelo: 'iPhone 14 Pro', variante: '256gb', nombre: 'iPhone 14 Pro 256 GB', base: 610, ventas: 17.6, tend: -0.02, titulos: ['iPhone 14 Pro 256 morado', 'iPhone 14 pro 256gb batería 90'] },
  { id: 10, clave: 'moviles|samsung|galaxy-s23|128gb', nicho: 'moviles', marca: 'Samsung', modelo: 'Galaxy S23', variante: '128gb', nombre: 'Samsung Galaxy S23 128 GB', base: 345, ventas: 15.1, tend: -0.06, titulos: ['Samsung S23 128gb negro', 'Galaxy S23 impecable con caja'] },
  { id: 11, clave: 'moviles|google|pixel-8|128gb', nicho: 'moviles', marca: 'Google', modelo: 'Pixel 8', variante: '128gb', nombre: 'Google Pixel 8 128 GB', base: 335, ventas: 7.9, tend: -0.04, titulos: ['Pixel 8 128gb obsidiana', 'Google pixel 8 libre'] },
  { id: 12, clave: 'moviles|apple|ipad-9|64gb', nicho: 'moviles', marca: 'Apple', modelo: 'iPad 9', variante: '64gb', nombre: 'iPad 9.ª gen 64 GB wifi', base: 205, ventas: 22.0, tend: 0.0, titulos: ['iPad 9 generación 64gb', 'iPad 10,2 64gb wifi con funda'] },
  { id: 13, clave: 'lego|75192', nicho: 'lego', marca: 'Lego', modelo: '75192', variante: null, nombre: 'Lego 75192 Halcón Milenario UCS', base: 640, ventas: 3.1, tend: 0.04, titulos: ['Lego 75192 Millennium Falcon montado', 'Lego halcón milenario UCS completo'] },
  { id: 14, clave: 'lego|42115', nicho: 'lego', marca: 'Lego', modelo: '42115', variante: null, nombre: 'Lego Technic 42115 Lamborghini Sián', base: 290, ventas: 4.4, tend: 0.02, titulos: ['Lego technic Lamborghini 42115', 'Lamborghini Sian lego con caja'] },
  { id: 15, clave: 'lego|75313', nicho: 'lego', marca: 'Lego', modelo: '75313', variante: null, nombre: 'Lego 75313 AT-AT UCS', base: 690, ventas: 2.2, tend: 0.05, titulos: ['Lego AT-AT 75313 completo', 'AT-AT lego ucs falta alguna pieza'] },
  { id: 16, clave: 'lego|10497', nicho: 'lego', marca: 'Lego', modelo: '10497', variante: null, nombre: 'Lego 10497 Galaxy Explorer', base: 78, ventas: 9.8, tend: 0.01, titulos: ['Lego galaxy explorer 10497', 'Lego icons nave galaxy explorer'] },
];

const FACTOR_GRADO: Record<T.Grado, number> = { A: 1.09, B: 1, C: 0.88, D: 0.62 };
const CIUDADES = ['Barcelona', 'Badalona', "L'Hospitalet", 'Sabadell', 'Terrassa', 'Madrid', 'Valencia', 'Girona', 'Zaragoza', 'Mataró', 'Sevilla', 'Granollers'];
const ARREGLO_NICHO: Record<string, string[]> = {
  consolas: ['joystick_drift', 'limpieza_pasta', 'limpieza_estetica', 'cargador_cable'],
  moviles: ['cargador_cable', 'reset_fabrica', 'limpieza_estetica'],
  lego: ['lego_piezas', 'limpieza_estetica'],
};
const BANDERAS = ['bajada_precio', 'vendedor_nuevo', 'pocas_fotos', 'republicado', 'precio_negociable', 'urgente', 'factura', 'caja_original'];

function estimarSim(f: FichaSim, g: T.Grado): T.Estimacion {
  const precio = Math.round(f.base * FACTOR_GRADO[g]);
  const n = g === 'D' ? entero(2, 6) : Math.max(3, Math.round(f.ventas * FACTOR_GRADO[g] * entre(0.7, 1.3)));
  const confianza: T.Confianza = n < 5 ? 'baja' : n < 12 ? 'media' : 'alta';
  const dias = Math.max(2, Math.round(entre(3, 12) * (f.nicho === 'lego' ? 2 : 1)));
  return {
    precio,
    rango: [Math.round(precio * 0.92), Math.round(precio * 1.1)],
    rapido: Math.round(precio * 0.92),
    maximo: Math.round(precio * 1.1),
    confianza,
    n_comparables: n,
    ventas_mes: r2(f.ventas * FACTOR_GRADO[g] * (g === 'D' ? 0.2 : 1)),
    dias_mediana: dias,
    tendencia: f.tend,
    curva: [0.88, 0.92, 0.96, 1, 1.04, 1.08, 1.12].map((k, i) => ({
      precio: Math.round(precio * k),
      dias: Math.round(dias * (0.45 + i * 0.32)),
      p14: r2(Math.max(0.12, 0.96 - i * 0.13)),
    })),
    ajustes_aplicados: { [`grado:${g}`]: Math.round(precio - f.base), 'extra:mando': f.nicho === 'consolas' ? 20 : 0 },
    comparables: [],
  };
}

function viaSim(compra: number, venta: number, nicho: string, conArreglo: string | null, dias: number): T.Via_Desglose {
  const envio_compra = nicho === 'moviles' ? 5 : 7;
  const material = 1.5;
  const arreglo = conArreglo ? ARREGLOS.find((a) => a.id === conArreglo) : undefined;
  const pieza = arreglo ? Number(arreglo.coste_pieza) : 0;
  const horas = arreglo ? r2(Number(arreglo.minutos) / 60 + 0.25) : 0.25;
  const coste_horas = r2(horas * 12);
  const exito = arreglo ? Number(arreglo.exito) : undefined;
  const riesgo = arreglo ? r2((1 - Number(arreglo.exito)) * (compra + pieza - compra * 0.7)) : 0;
  const margen = venta - compra;
  const iva_rebu = margen > 0 ? r2((margen * 21) / 121) : 0;
  const perdidas = margen > 0 ? r2(margen * 0.08) : 0;
  const beneficio = r2(venta - compra - envio_compra - material - pieza - coste_horas - riesgo - iva_rebu - perdidas);
  const inversion = compra + envio_compra + pieza + material;
  return {
    precio_venta: venta,
    compra,
    envio_compra,
    envio_venta: 0,
    comision: 0,
    material,
    pieza,
    horas,
    coste_horas,
    riesgo,
    iva_rebu,
    perdidas,
    beneficio,
    rentabilidad: r2(beneficio / inversion),
    dias_venta: dias,
    prob_14d: r2(Math.min(0.95, 14 / (dias + 6))),
    ...(arreglo ? { arreglo_id: arreglo.id, exito } : {}),
  };
}

// ───────── tablas en memoria ─────────
const ARREGLOS: T.Arreglo[] = [
  { id: 'joystick_drift', nombre: 'Cambiar joystick con drift', nichos: ['consolas'], coste_pieza: 8, minutos: 30, exito: 0.9, grado_desde: 'D', grado_hasta: 'B', detecta: ['drift', 'joystick', 'se mueve solo', 'stick'], activo: true, se_hacer: true },
  { id: 'limpieza_pasta', nombre: 'Limpieza a fondo + pasta térmica', nichos: ['consolas'], coste_pieza: 5, minutos: 30, exito: 0.95, grado_desde: 'C', grado_hasta: 'B', detecta: ['ruido', 'ventilador', 'se calienta', 'hace ruido'], activo: true, se_hacer: false },
  { id: 'limpieza_estetica', nombre: 'Limpieza estética a fondo', nichos: ['consolas', 'moviles', 'lego'], coste_pieza: 2, minutos: 20, exito: 0.98, grado_desde: 'C', grado_hasta: 'B', detecta: ['sucio', 'polvo', 'marcas'], activo: true, se_hacer: true },
  { id: 'cargador_cable', nombre: 'Añadir cargador/cable que falta', nichos: ['consolas', 'moviles'], coste_pieza: 6, minutos: 5, exito: 0.99, grado_desde: null, grado_hasta: null, detecta: ['sin cargador', 'sin cable', 'no incluye cargador'], activo: true, se_hacer: true },
  { id: 'reset_fabrica', nombre: 'Restaurar de fábrica y actualizar', nichos: ['consolas', 'moviles'], coste_pieza: 0, minutos: 20, exito: 0.97, grado_desde: null, grado_hasta: null, detecta: ['no se resetear', 'con cuenta'], activo: true, se_hacer: false },
  { id: 'lego_piezas', nombre: 'Completar piezas sueltas de Lego (pocas)', nichos: ['lego'], coste_pieza: 10, minutos: 30, exito: 0.85, grado_desde: 'C', grado_hasta: 'B', detecta: ['falta alguna pieza', 'faltan piezas', 'incompleto'], activo: true, se_hacer: false },
];

const AJUSTES: T.Ajustes = {
  nichos: ['consolas', 'moviles', 'lego'],
  zona: { lat: 41.3874, lon: 2.1686, ciudad: 'Barcelona', radio_km_mano: 30, toda_espana_envio: true },
  beneficio_min: 30,
  beneficio_min_arreglo: 50,
  rentabilidad_min: 0.2,
  presupuesto_mes: 1500,
  tope_articulo: 400,
  gasto_max_dia: 500,
  euro_hora: 12,
  arreglo_max_coste: 15,
  arreglo_max_min: 30,
  comision_venta_pct: 0,
  envio_medio: { consolas: 7, moviles: 5, lego: 7 },
  perdidas_pct: 0.08,
  iva_rebu: true,
  aviso_nota_min: 70,
  limite_botones_hora: 20,
  ia_activa: false,
  negociador_modo: 'borrador',
  compra_auto: false,
  chats_nuevos_dia: 15,
};

interface AnuncioSim extends T.Anuncio {
  ficha: FichaSim;
}
const ANUNCIOS: AnuncioSim[] = [];
const OPORTUNIDADES: T.Oportunidad[] = [];

function crearAnuncio(f: FichaSim, i: number, estado = 'activo'): AnuncioSim {
  const g = elige<T.Grado>(['A', 'B', 'B', 'B', 'C', 'C', 'D']);
  const precio = Math.round(f.base * FACTOR_GRADO[g] * entre(0.7, 1.1));
  const titulo = elige(f.titulos);
  const itemId = String(1_000_000_000 + entero(0, 899_999_999));
  const pub = entero(5, 60 * 24 * 9);
  return {
    id: `wallapop:${itemId}`,
    plataforma: 'wallapop',
    nicho: f.nicho,
    titulo,
    descripcion: `${titulo}. ${elige(['Funciona perfectamente, la vendo porque ya no la uso.', 'Con caja y ticket de compra. Entrega en mano o envío.', 'Tiene alguna marca de uso, nada importante. Precio poco negociable.', 'Va bien, la he limpiado. Si te interesa escríbeme.'])}`,
    precio,
    precio_inicial: azar() < 0.3 ? Math.round(precio * 1.12) : precio,
    foto: null,
    imagenes: [],
    url: `https://es.wallapop.com/item/${titulo.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${itemId}`,
    estado,
    grado: g,
    ciudad: elige(CIUDADES),
    envio: azar() < 0.75,
    condicion: elige(['as_good_as_new', 'good', 'fair', 'new']),
    publicado_en: haceMin(pub + i),
    primera_vez: haceMin(pub + i),
    vistas: entero(12, 900),
    favoritos: entero(0, 40),
    conversaciones: entero(0, 9),
    extras: f.nicho === 'consolas' ? { mandos: entero(1, 2), caja: azar() < 0.5 } : f.nicho === 'moviles' ? { bateria: entero(78, 100), caja: azar() < 0.4 } : { caja: azar() < 0.6, instrucciones: azar() < 0.7 },
    problemas: [],
    arreglable: [],
    ficha_id: f.id,
    ficha: f,
  };
}

function iniciar() {
  let n = 0;
  for (const f of FICHAS) {
    const cuantos = entero(2, 4);
    for (let k = 0; k < cuantos + 5; k++) ANUNCIOS.push(crearAnuncio(f, n++));
  }
  for (const a of ANUNCIOS.slice()) {
    const f = a.ficha;
    const g = a.grado as T.Grado;
    const est = estimarSim(f, g);
    const compra = Number(a.precio);
    const ventaA = Math.round(Number(est.precio) * 0.97);
    const viaA = viaSim(compra, ventaA, f.nicho, null, Number(est.dias_mediana));
    let viaB: T.Via_Desglose | null = null;
    let arreglo: string | null = null;
    if (g === 'C' || g === 'D') {
      arreglo = elige(ARREGLO_NICHO[f.nicho]);
      a.arreglable = [arreglo];
      a.problemas = g === 'D' ? [elige(['drift', 'ruido_ventilador', 'faltan_piezas'])] : [];
      viaB = viaSim(compra, Math.round(f.base * 0.97), f.nicho, arreglo, Number(est.dias_mediana) + 2);
    }
    const elegida: T.Via = viaB && Number(viaB.beneficio) > Number(viaA.beneficio) ? 'B' : 'A';
    const v = elegida === 'B' && viaB ? viaB : viaA;
    if (Number(v.beneficio) < 8) continue;
    const banderas: string[] = [];
    if (Number(a.precio_inicial) > Number(a.precio)) banderas.push('bajada_precio');
    if (azar() < 0.35) banderas.push(elige(BANDERAS.filter((b) => b !== 'bajada_precio')));
    if (est.confianza === 'baja') banderas.push('confianza_baja');
    if (elegida === 'B' && arreglo && !ARREGLOS.find((x) => x.id === arreglo)?.se_hacer) banderas.push('arreglo_no_sabes');
    const rent = Number(v.rentabilidad);
    const riesgo: T.Riesgo = elegida === 'B' ? (Number(v.riesgo) > 15 ? 'alto' : 'medio') : est.confianza === 'baja' ? 'medio' : 'bajo';
    const nota = Math.max(5, Math.min(97, Math.round(34 + rent * 60 + Number(v.beneficio) * 0.18 + (est.confianza === 'alta' ? 10 : 0) - (riesgo === 'alto' ? 15 : 0) - (est.confianza === 'baja' ? 20 : 0))));
    const apertura = Math.round(compra * 0.86 / 5) * 5;
    const maximo = Math.round(Math.min(compra, Number(est.precio) * 0.78));
    const dist = a.ciudad === 'Barcelona' ? entre(1, 9) : ['Madrid', 'Valencia', 'Sevilla', 'Zaragoza'].includes(a.ciudad!) ? entre(280, 830) : entre(10, 95);
    OPORTUNIDADES.push({
      anuncio_id: a.id,
      calculada_en: haceMin(entero(1, 50)),
      via: elegida,
      arreglo_id: elegida === 'B' ? arreglo : null,
      precio_compra: compra,
      precio_venta: Number(v.precio_venta),
      costes: r2(Number(v.precio_venta) - compra - Number(v.beneficio)),
      beneficio: v.beneficio,
      rentabilidad: v.rentabilidad,
      dias_venta: v.dias_venta,
      prob_14d: v.prob_14d,
      riesgo,
      banderas,
      nota,
      apertura,
      maximo,
      desglose: { A: viaA, B: viaB, elegida, precio_ref: est },
      estado: azar() < 0.7 ? 'nueva' : 'vista',
      avisada_en: nota >= 70 ? haceMin(entero(1, 200)) : null,
      titulo: a.titulo,
      foto: null,
      url: a.url,
      nicho: f.nicho,
      ficha_nombre: f.nombre,
      grado: g,
      ciudad: a.ciudad,
      envio: a.envio ?? null,
      publicado_en: a.publicado_en,
      distancia_km: r2(dist),
    });
  }
}
iniciar();

// Negociaciones de ejemplo
const NEGOCIACIONES: T.Negociacion[] = (() => {
  const ops = OPORTUNIDADES.slice().sort((x, y) => Number(y.nota) - Number(x.nota)).slice(0, 5);
  const est: T.EstadoNegociacion[] = ['preparada', 'ofertado', 'contraoferta', 'humano', 'cerrada'];
  return ops.map((o, i) => {
    o.estado = 'negociando';
    const a = ANUNCIOS.find((x) => x.id === o.anuncio_id)!;
    const ap = Number(o.apertura);
    const mx = Number(o.maximo);
    const m: T.MensajeNegociacion[] = [];
    const t0 = 60 * (i + 2) * 5;
    if (est[i] === 'preparada') {
      m.push({ de: 'bot', texto: `Hola! ¿Sigue disponible la ${o.ficha_nombre}? Si está bien te ofrezco ${ap} € y paso a recogerla esta semana.`, en: haceMin(t0), enviado: false });
    } else {
      m.push({ de: 'bot', texto: `Hola! ¿Sigue disponible? ¿Funciona todo bien y tiene algún golpe?`, en: haceMin(t0), enviado: true });
      m.push({ de: 'vendedor', texto: 'Sí, sigue disponible. Va perfecta, solo alguna marca pequeña de uso.', en: haceMin(t0 - 30), enviado: true });
      m.push({ de: 'bot', texto: `Perfecto. Te ofrezco ${ap} € con envío por Wallapop, si te va bien lo compro ahora.`, en: haceMin(t0 - 40), enviado: true });
      if (est[i] !== 'ofertado') m.push({ de: 'vendedor', texto: `Por ${Math.round((ap + Number(o.precio_compra)) / 2)} te la dejo, menos no.`, en: haceMin(t0 - 70), enviado: true });
      if (est[i] === 'contraoferta') m.push({ de: 'bot', texto: `Te puedo llegar a ${Math.round((ap + mx) / 2)} €, es lo máximo que puedo. Si te cuadra la compro hoy.`, en: haceMin(t0 - 75), enviado: false });
      if (est[i] === 'cerrada') m.push({ de: 'pau', texto: `Hecho, ${Math.round((ap + mx) / 2)} €. Te la compro ahora.`, en: haceMin(t0 - 90), enviado: true });
    }
    return {
      id: 100 + i,
      anuncio_id: o.anuncio_id,
      estado: est[i],
      modo: 'borrador',
      apertura: ap,
      maximo: mx,
      precio_actual: est[i] === 'preparada' ? ap : Math.round((ap + mx) / 2),
      precio_acordado: est[i] === 'cerrada' ? Math.round((ap + mx) / 2) : null,
      mensajes: m,
      motivo_humano: est[i] === 'humano' ? 'El vendedor pregunta si puede quedar en persona en Badalona' : null,
      creada_en: haceMin(t0 + 10),
      actualizada_en: m[m.length - 1].en!,
      anuncio: a,
    };
  });
})();

// Stock de ejemplo
const STOCK: T.Stock[] = [
  ['PS5 Digital + 1 mando', 'B', 'en_camino', 248, 7, 0, null, 41],
  ['Nintendo Switch OLED blanca', 'C', 'arreglando', 160, 7, 8, 'joystick_drift', 38],
  ['iPhone 13 128 GB medianoche', 'B', 'en_casa', 255, 5, 0, null, 36],
  ['Lego 42115 Lamborghini Sián', 'A', 'fotos', 205, 7, 0, null, 52],
  ['Xbox Series S 512 GB', 'B', 'publicado', 120, 7, 5, 'limpieza_pasta', 31],
  ['Steam Deck OLED 512 GB', 'A', 'publicado', 360, 0, 0, null, 47],
  ['Mando DualSense blanco', 'D', 'vendido', 14, 4, 8, 'joystick_drift', 9],
  ['iPad 9.ª gen 64 GB', 'B', 'vendido', 150, 5, 0, null, 32],
  ['Nintendo Switch Lite turquesa', 'B', 'vendido', 72, 6, 0, null, 24],
  ['Lego 10497 Galaxy Explorer', 'A', 'vendido', 48, 7, 0, null, 15],
].map(([titulo, grado, estado, compra, envio, arreglo, arreglo_id, est], i) => {
  const vendido = estado === 'vendido';
  const venta = vendido ? Number(compra) + Number(envio) + Number(arreglo) + Number(est) + entero(-9, 14) : null;
  return {
    id: i + 1,
    anuncio_id: null,
    ficha_id: null,
    titulo: titulo as string,
    grado: grado as T.Grado,
    estado: estado as T.EstadoStock,
    comprado_en: haceMin(60 * 24 * (12 - i) + 30),
    precio_compra: compra as number,
    coste_envio: envio as number,
    coste_arreglo: arreglo as number,
    arreglo_id: arreglo_id as string | null,
    minutos_reales: arreglo ? entero(15, 40) : null,
    beneficio_estimado: est as number,
    precio_publicado: estado === 'publicado' || vendido ? Math.round(Number(compra) * 1.35) : null,
    publicado_en: estado === 'publicado' || vendido ? haceMin(60 * 24 * (6 - i / 2)) : null,
    vendido_en: vendido ? haceMin(60 * 24 * (9 - i) ) : null,
    precio_venta: venta,
    comision: 0,
    envio_venta: 0,
    fotos: [],
    notas: i === 1 ? 'Drift en el joycon izquierdo, pieza pedida a AliExpress' : null,
  };
});

const AVISOS: T.Aviso[] = [
  { id: 1, tipo: 'chollo', titulo: 'Chollo: PS5 Digital a 228 €', cuerpo: 'Beneficio estimado 46 €, nota 88. Se vende en ~6 días.', datos: {}, creado_en: haceMin(14), enviado_en: haceMin(14), leido: false },
  { id: 2, tipo: 'trato', titulo: 'El vendedor de la Switch OLED ha contestado', cuerpo: '«Por 180 te la dejo, menos no.»', datos: {}, creado_en: haceMin(52), enviado_en: haceMin(52), leido: false },
  { id: 3, tipo: 'vigilante', titulo: 'Wallapop frenado 30 min', cuerpo: 'Respuesta 429 en la búsqueda «iphone 14». Se reanuda solo.', datos: {}, creado_en: haceMin(190), enviado_en: haceMin(190), leido: true },
];

// ───────── Ampliación 9/11: ofertas, a la venta y envíos ─────────
function ofertasDe(o: T.Oportunidad): T.Ofertas {
  const ap = Number(o.apertura);
  const mx = Math.max(ap, Number(o.maximo));
  const d = mx - ap;
  const escalera = Array.from(new Set([ap, ap + d * 0.5, ap + d * 0.8, mx].map((x) => Math.round(x))));
  return { sugerida: ap, escalera, maximo: mx, pedido: o.precio_compra };
}

// Datos de cómo va cada artículo publicado (vistas, favoritos...) y precio sugerido/rápido.
const VENTA_INFO = new Map<number, { sug: number; rap: number; vistas: number; fav: number; chats: number; dias: number }>();
for (const s of STOCK) {
  const base = Number(s.precio_compra) + Number(s.coste_envio) + Number(s.coste_arreglo) + Number(s.beneficio_estimado) * 1.35;
  VENTA_INFO.set(s.id, { sug: Math.round(base / 5) * 5, rap: Math.round((base * 0.93) / 5) * 5, vistas: entero(40, 600), fav: entero(1, 30), chats: entero(0, 8), dias: entero(2, 20) });
}
// Uno más en «fotos» y ajustar el publicado más antiguo para que tenga recomendación de bajar.
STOCK.forEach((s) => {
  if (s.estado === 'publicado') {
    s.precio_sugerido = VENTA_INFO.get(s.id)!.sug;
    s.plataformas = [{ plataforma: 'wallapop', url: `https://es.wallapop.com/item/segundea-${s.id}`, item_id: String(1_200_000_000 + s.id), precio: s.precio_publicado, desde: s.publicado_en }];
    s.bajadas = [];
  }
});
{
  const xbox = STOCK.find((s) => s.titulo.startsWith('Xbox'));
  if (xbox) {
    const v = VENTA_INFO.get(xbox.id)!;
    v.dias = 19;
    v.vistas = 412;
    v.fav = 3;
    v.chats = 0;
    xbox.bajadas = [{ precio: Number(xbox.precio_publicado) + 10, en: haceMin(60 * 24 * 8), antes: Number(xbox.precio_publicado) + 10 }];
  }
}

function articuloVenta(s: T.Stock): T.ArticuloVenta {
  const v = VENTA_INFO.get(s.id) ?? { sug: Math.round(Number(s.precio_compra) * 1.3), rap: Math.round(Number(s.precio_compra) * 1.2), vistas: 0, fav: 0, chats: 0, dias: 0 };
  const publicado = s.estado === 'publicado';
  const precio = num0(s.precio_publicado) ?? v.sug;
  const coste = Number(s.precio_compra) + Number(s.coste_envio) + Number(s.coste_arreglo);
  const margen = precio - coste;
  let rec: T.Recomendacion | null = null;
  if (publicado && v.dias > 14) rec = { accion: 'bajar', precio: v.rap, motivo: `Lleva ${v.dias} días y la mediana de su ficha es 7. Con ${v.fav} favoritos y ningún chat, el precio asusta.` };
  else if (publicado && precio > v.sug * 1.15) rec = { accion: 'bajar', precio: v.sug, motivo: 'Está bastante por encima de lo que se vende.' };
  else if (publicado && v.chats >= 5 && v.dias < 3) rec = { accion: 'subir', precio: Math.round(precio * 1.05), motivo: 'Muchos chats en poco tiempo: hay margen para pedir algo más.' };
  else if (publicado) rec = { accion: 'mantener', precio, motivo: 'Va al ritmo normal de su ficha.' };
  return {
    ...s,
    foto: null,
    dias_publicado: publicado ? v.dias : null,
    precio_publicado: s.precio_publicado,
    precio_sugerido: v.sug,
    precio_rapido: v.rap,
    vistas: publicado ? v.vistas : null,
    favoritos: publicado ? v.fav : null,
    conversaciones: publicado ? v.chats : null,
    recomendacion: rec,
    beneficio_si_vende: r2(margen > 0 ? margen - (margen * 21) / 121 : margen),
  };
}
function num0(x: T.Num) {
  return x === null || x === undefined || x === '' ? null : Number(x);
}

const ENVIOS: T.Envio[] = [];
let siguienteEnvio = 1;
function nuevoEnvio(s: T.Stock, sentido: T.SentidoEnvio, estado: T.EstadoEnvio, extra: Partial<T.Envio> = {}): T.Envio {
  const e: T.Envio = {
    id: siguienteEnvio++,
    stock_id: s.id,
    sentido,
    estado,
    transportista: null,
    seguimiento: null,
    coste: sentido === 'entrada' ? s.coste_envio : 0,
    plazo_envio: null,
    creado_en: s.comprado_en,
    enviado_en: null,
    entregado_en: null,
    confirmado_en: null,
    notas: null,
    titulo: s.titulo,
    foto: null,
    precio: sentido === 'entrada' ? s.precio_compra : s.precio_venta,
    contraparte_ciudad: elige(CIUDADES),
    ...extra,
  };
  ENVIOS.unshift(e);
  return e;
}
{
  const horas = (h: number) => new Date(AHORA + h * 3_600_000).toISOString();
  const por = (t: string) => STOCK.find((s) => s.titulo.startsWith(t))!;
  nuevoEnvio(por('PS5 Digital'), 'entrada', 'en_transito', { transportista: 'Correos', seguimiento: 'DEMO0000000001', enviado_en: haceMin(60 * 30) });
  nuevoEnvio(por('Nintendo Switch OLED'), 'entrada', 'entregado', { transportista: 'SEUR', seguimiento: 'DEMO0000000002', enviado_en: haceMin(60 * 24 * 9), entregado_en: haceMin(60 * 24 * 7) });
  nuevoEnvio(por('iPhone 13'), 'entrada', 'incidencia', { transportista: 'InPost', seguimiento: 'DEMO0000000003', enviado_en: haceMin(60 * 24 * 6), notas: 'Lleva 5 días en el punto de origen sin moverse' });
  nuevoEnvio(por('Mando DualSense'), 'salida', 'pendiente', { plazo_envio: horas(9) });
  nuevoEnvio(por('iPad 9'), 'salida', 'enviado', { transportista: 'Correos', seguimiento: 'DEMO0000000004', enviado_en: haceMin(60 * 20), plazo_envio: horas(-30) });
  nuevoEnvio(por('Nintendo Switch Lite'), 'salida', 'entregado', { transportista: 'Correos', seguimiento: 'DEMO0000000005', enviado_en: haceMin(60 * 24 * 4), entregado_en: haceMin(60 * 52) });
  nuevoEnvio(por('Lego 10497'), 'salida', 'confirmado', { transportista: 'SEUR', seguimiento: 'DEMO0000000006', enviado_en: haceMin(60 * 24 * 6), entregado_en: haceMin(60 * 24 * 4), confirmado_en: haceMin(60 * 24 * 3) });
}

function contadoresEnvios(): T.ContadoresEnvios {
  return {
    por_enviar: ENVIOS.filter((e) => e.sentido === 'salida' && ['pendiente', 'preparando'].includes(e.estado)).length,
    en_camino_a_mi: ENVIOS.filter((e) => e.sentido === 'entrada' && ['pendiente', 'preparando', 'enviado', 'en_transito'].includes(e.estado)).length,
    incidencias: ENVIOS.filter((e) => e.estado === 'incidencia').length,
    sin_confirmar: ENVIOS.filter((e) => e.sentido === 'salida' && e.estado === 'entregado').length,
  };
}

function sumarDiasHabiles(d: number) {
  const t = new Date();
  let n = 0;
  while (n < d) {
    t.setDate(t.getDate() + 1);
    if (t.getDay() !== 0 && t.getDay() !== 6) n++;
  }
  return t.toISOString();
}

// ───────── Contabilidad (ampliación 9/11 b) ─────────
interface OpSim { fecha: string; fecha_compra: string; titulo: string; stock_id: number | null; venta: number; compra: number; costes: number; plataforma: string }
const HISTORICO: OpSim[] = (() => {
  const titulos = ['PS4 Slim 500 GB', 'Mando DualSense negro', 'Nintendo Switch Lite gris', 'iPhone 12 64 GB', 'Lego 75257 Halcón Milenario', 'Xbox Series S', 'AirPods Pro 2', 'Lego 10281 Bonsái', 'Nintendo 3DS XL', 'Samsung Galaxy S21', 'Joy-Con pareja', 'Lego 42141 McLaren F1', 'iPad 8 32 GB', 'PS5 mando + base de carga'];
  const xs: OpSim[] = [];
  for (let i = 0; i < 27; i++) {
    const dia = new Date(Date.UTC(2026, 6, 20) + i * 3.6 * 86_400_000);
    const compra = entero(30, 260);
    const costes = entero(4, 14);
    const margen = entero(-6, 60);
    xs.push({
      fecha: dia.toISOString().slice(0, 10),
      fecha_compra: new Date(dia.getTime() - entero(5, 18) * 86_400_000).toISOString().slice(0, 10),
      titulo: elige(titulos),
      stock_id: null,
      venta: compra + costes + margen,
      compra,
      costes,
      plataforma: i % 6 === 5 ? 'vinted' : 'wallapop',
    });
  }
  return xs;
})();

function operacionesSim(): OpSim[] {
  const propias: OpSim[] = STOCK.filter((x) => x.estado === 'vendido' && x.vendido_en).map((x) => ({
    fecha: x.vendido_en!.slice(0, 10),
    fecha_compra: x.comprado_en.slice(0, 10),
    titulo: x.titulo,
    stock_id: x.id,
    venta: Number(x.precio_venta),
    compra: Number(x.precio_compra),
    costes: Number(x.coste_envio) + Number(x.coste_arreglo) + Number(x.comision) + Number(x.envio_venta),
    plataforma: x.plataformas?.[0]?.plataforma ?? 'wallapop',
  }));
  return [...HISTORICO, ...propias];
}
const ivaOp = (o: OpSim) => {
  const m = o.venta - o.compra - o.costes;
  return m > 0 ? r2((m * 21) / 121) : 0;
};

let siguienteGasto = 1;
const JUSTIFICANTES = new Map<string, string>();
const GASTOS: T.Gasto[] = [
  ['2026-07-31', 'Cuota de autónomo julio', 'cuota_autonomo', 88.61, 0, true, null],
  ['2026-08-31', 'Cuota de autónomo agosto', 'cuota_autonomo', 88.61, 0, true, null],
  ['2026-09-30', 'Cuota de autónomo septiembre', 'cuota_autonomo', 88.61, 0, true, null],
  ['2026-08-12', 'Cajas y papel burbuja', 'material', 23.9, 4.15, true, 'Amazon'],
  ['2026-09-03', 'Kit de destornilladores iFixit', 'herramientas', 39.99, 6.94, true, 'iFixit'],
  ['2026-09-18', 'Joysticks de recambio (x6)', 'material', 14.2, 0, true, 'AliExpress'],
  ['2026-10-01', 'Gestoría tercer trimestre', 'gestoria', 60.5, 10.5, true, 'Gestoría Puig'],
  ['2026-10-14', 'Pasta térmica y alcohol isopropílico', 'material', 12.4, 2.15, true, 'Amazon'],
  ['2026-10-31', 'Cuota de autónomo octubre', 'cuota_autonomo', 88.61, 0, true, null],
  ['2026-11-02', 'Gasolina recogidas en mano', 'transporte', 35, 6.07, false, 'Repsol'],
  ['2026-11-05', 'Suscripción herramienta de fotos', 'ia_software', 12.1, 2.1, true, 'Canva'],
  ['2026-11-07', 'Etiquetas de envío', 'envios', 6.5, 1.13, true, 'Correos'],
].map(([fecha, concepto, categoria, importe, iva, deducible, proveedor]) => ({
  id: siguienteGasto++,
  fecha: fecha as string,
  concepto: concepto as string,
  categoria: categoria as T.CategoriaGasto,
  importe: importe as number,
  iva_soportado: iva as number,
  deducible: deducible as boolean,
  stock_id: null,
  proveedor: proveedor as string | null,
  justificante: (iva as number) > 0 ? `2026/${(fecha as string).slice(5, 7)}/ticket-${siguienteGasto - 1}.jpg` : null,
  notas: null,
  creado_en: `${fecha}T10:00:00+01:00`,
}));

function libroSim(): T.LineaLibro[] {
  const xs: T.LineaLibro[] = [];
  for (const o of operacionesSim()) {
    const iva = ivaOp(o);
    xs.push({ fecha: o.fecha, tipo: 'ingreso', concepto: `Venta: ${o.titulo} (${o.plataforma})`, categoria: 'venta', importe: o.venta, iva, base: r2(o.venta - iva), stock_id: o.stock_id, gasto_id: null, justificante: null });
    xs.push({ fecha: o.fecha_compra, tipo: 'gasto', concepto: `Compra: ${o.titulo}`, categoria: 'existencias', importe: o.compra + o.costes, iva: 0, base: o.compra + o.costes, stock_id: o.stock_id, gasto_id: null, justificante: null });
  }
  for (const x of STOCK.filter((x) => x.estado !== 'vendido')) {
    const c = Number(x.precio_compra) + Number(x.coste_envio) + Number(x.coste_arreglo);
    xs.push({ fecha: x.comprado_en.slice(0, 10), tipo: 'gasto', concepto: `Compra: ${x.titulo}`, categoria: 'existencias', importe: c, iva: 0, base: c, stock_id: x.id, gasto_id: null, justificante: null });
  }
  for (const g of GASTOS) {
    xs.push({ fecha: g.fecha, tipo: 'gasto', concepto: g.concepto, categoria: g.categoria, importe: g.importe, iva: g.iva_soportado, base: r2(Number(g.importe) - Number(g.iva_soportado)), stock_id: g.stock_id, gasto_id: g.id, justificante: g.justificante });
  }
  return xs.sort((a, b) => b.fecha.localeCompare(a.fecha));
}

const enTrimestre = (fecha: string, anio: number, t: number) => Number(fecha.slice(0, 4)) === anio && Math.ceil(Number(fecha.slice(5, 7)) / 3) === t;
const PLAZOS = ['04-20', '07-20', '10-20', '01-30'];

function trimestreSim(anio: number, t: number): T.Trimestre {
  const ops = operacionesSim().filter((o) => enTrimestre(o.fecha, anio, t));
  const libro = libroSim();
  const compras = libro.filter((l) => l.categoria === 'existencias' && enTrimestre(l.fecha, anio, t)).reduce((s, l) => s + Number(l.importe), 0);
  const gs = GASTOS.filter((g) => enTrimestre(g.fecha, anio, t));
  const ingresos = ops.reduce((s, o) => s + o.venta, 0);
  const iva_rebu = r2(ops.reduce((s, o) => s + ivaOp(o), 0));
  const iva_soportado = r2(gs.filter((g) => g.deducible).reduce((s, g) => s + Number(g.iva_soportado), 0));
  // 130 acumulado del año hasta este trimestre
  let pagosPrevios = 0;
  let pago = 0;
  let rend = 0;
  for (let k = 1; k <= t; k++) {
    const opsK = operacionesSim().filter((o) => Number(o.fecha.slice(0, 4)) === anio && Math.ceil(Number(o.fecha.slice(5, 7)) / 3) <= k);
    const ingBase = opsK.reduce((s, o) => s + o.venta - ivaOp(o), 0);
    const gastosK = libro.filter((l) => l.tipo === 'gasto' && Number(l.fecha.slice(0, 4)) === anio && Math.ceil(Number(l.fecha.slice(5, 7)) / 3) <= k)
      .filter((l) => l.gasto_id === null || GASTOS.find((g) => g.id === l.gasto_id)?.deducible)
      .reduce((s, l) => s + Number(l.base), 0);
    rend = r2(ingBase - gastosK);
    pago = Math.max(0, r2(rend * 0.2 - pagosPrevios));
    pagosPrevios += pago;
  }
  return {
    anio,
    t,
    ingresos: r2(ingresos),
    compras: r2(compras),
    gastos: r2(gs.reduce((s, g) => s + Number(g.importe), 0)),
    margen_rebu: r2(ops.reduce((s, o) => s + Math.max(0, o.venta - o.compra - o.costes), 0)),
    iva_rebu,
    iva_soportado,
    m303: { resultado: r2(iva_rebu - iva_soportado) },
    m130: { rendimiento_acumulado: rend, pago },
    operaciones: ops
      .sort((a, b) => b.fecha.localeCompare(a.fecha))
      .map((o) => ({ fecha: o.fecha, concepto: o.titulo, stock_id: o.stock_id, precio_venta: o.venta, precio_compra: o.compra, costes: o.costes, margen: r2(o.venta - o.compra - o.costes), iva: ivaOp(o) })),
    plazo: t === 4 ? `${anio + 1}-${PLAZOS[3]}` : `${anio}-${PLAZOS[t - 1]}`,
  };
}

function anioSim(anio: number): T.AnioContable {
  const ts = [1, 2, 3, 4].map((t) => trimestreSim(anio, t));
  const suma = (k: keyof T.Trimestre) => r2(ts.reduce((s, x) => s + Number(x[k] ?? 0), 0));
  const porPlat = new Map<string, { ventas: number; importe: number }>();
  for (const o of operacionesSim().filter((o) => o.fecha.startsWith(String(anio)))) {
    const e = porPlat.get(o.plataforma) ?? { ventas: 0, importe: 0 };
    e.ventas++;
    e.importe += o.venta;
    porPlat.set(o.plataforma, e);
  }
  return {
    anio,
    trimestres: ts,
    total: { ingresos: suma('ingresos'), compras: suma('compras'), gastos: suma('gastos'), iva_rebu: suma('iva_rebu'), iva_soportado: suma('iva_soportado'), m303: { resultado: r2(ts.reduce((s, x) => s + Number(x.m303.resultado), 0)) }, m130: { rendimiento_acumulado: ts[3].m130.rendimiento_acumulado, pago: r2(ts.reduce((s, x) => s + Number(x.m130.pago), 0)) } },
    dac7: [...porPlat].map(([plataforma, v]) => ({ plataforma, ventas: v.ventas, importe: r2(v.importe) })),
  };
}

function ticketSvg(texto: string) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="360" height="520" viewBox="0 0 360 520"><rect width="360" height="520" fill="#fbfaf6"/><g font-family="monospace" font-size="16" fill="#222"><text x="30" y="50" font-size="20">TICKET SIMULADO</text><text x="30" y="90">${texto.replace(/[<&]/g, '')}</text><text x="30" y="130">----------------------------</text><text x="30" y="170">BASE         ...</text><text x="30" y="200">IVA 21 %     ...</text><text x="30" y="240" font-size="20">TOTAL        ...</text></g></svg>`;
}

export async function descargaSimulada(ruta: string, nombre: string): Promise<{ blob: Blob; nombre: string }> {
  await esperar(250);
  if (ruta.startsWith('/contabilidad/justificante/')) {
    const r = decodeURIComponent(ruta.replace('/contabilidad/justificante/', ''));
    const dataUrl = JUSTIFICANTES.get(r);
    if (dataUrl) return { blob: await (await fetch(dataUrl)).blob(), nombre };
    return { blob: new Blob([ticketSvg(r)], { type: 'image/svg+xml' }), nombre: nombre.replace(/\.\w+$/, '.svg') };
  }
  if (ruta.startsWith('/contabilidad/exportar')) {
    const q = new URLSearchParams(ruta.split('?')[1] ?? '');
    if (q.get('formato') === 'xlsx') throw new FalloApi('En modo simulado solo se genera el CSV; el Excel lo hace la API real.', 501);
    const anio = Number(q.get('anio'));
    const t = q.get('t') ? Number(q.get('t')) : null;
    const filas = libroSim().filter((l) => (t ? enTrimestre(l.fecha, anio, t) : l.fecha.startsWith(String(anio))));
    const csv = ['fecha;tipo;concepto;categoria;importe;iva;base', ...filas.map((l) => [l.fecha, l.tipo, `"${l.concepto}"`, l.categoria, l.importe, l.iva, l.base].map((x) => String(x).replace('.', ',')).join(';'))].join('\n');
    return { blob: new Blob(['﻿' + csv], { type: 'text/csv' }), nombre };
  }
  throw new FalloApi('Descarga simulada desconocida.', 404);
}

let siguienteTarea = 500;
const TAREAS = new Map<number, { t: T.Tarea; inicio: number; pasos: string[]; final: () => Record<string, unknown> }>();
let botonesUsados = 17;

// ───────── enrutador ─────────
function sinAcentos(s: string) {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}

function corta(a: T.Anuncio): T.AnuncioCorto {
  return { id: a.id, titulo: a.titulo, precio: a.precio, foto: a.foto, url: a.url, estado: a.estado, grado: a.grado, ciudad: a.ciudad, publicado_en: a.publicado_en };
}

function serieFicha(f: FichaSim): T.PuntoSerie[] {
  const s: T.PuntoSerie[] = [];
  for (const g of ['A', 'B', 'C'] as T.Grado[]) {
    let p = f.base * FACTOR_GRADO[g] * (1 + f.tend * 2.2);
    for (let d = 60; d >= 0; d -= 3) {
      p = p * (1 - f.tend / 20) + entre(-0.012, 0.012) * p;
      s.push({
        fecha: new Date(AHORA - d * 86_400_000).toISOString().slice(0, 10),
        grado: g,
        mediana: Math.round(p),
        ventas_mes: r2(f.ventas * FACTOR_GRADO[g] * entre(0.75, 1.2) * (g === 'C' ? 0.5 : 1)),
        activos: entero(4, 30),
      });
    }
  }
  return s;
}

function avanzarTarea(id: number): T.Tarea {
  const e = TAREAS.get(id);
  if (!e) throw new FalloApi('Esa tarea no existe.', 404);
  const t = (Date.now() - e.inicio) / 1000;
  const paso = Math.floor(t / 1.2);
  if (paso >= e.pasos.length) {
    e.t = { ...e.t, estado: 'hecha', progreso: 'Hecho', resultado: e.final() };
  } else {
    e.t = { ...e.t, estado: paso === 0 ? 'pendiente' : 'en_curso', progreso: e.pasos[paso] };
  }
  return e.t;
}

function nuevaTarea(tipo: string, pasos: string[], final: () => Record<string, unknown>): { tarea_id: number } {
  const limite = Number(AJUSTES.limite_botones_hora);
  if (botonesUsados >= limite) {
    throw new FalloApi(`Has usado los ${limite} botones de esta hora. Espera un poco para no llamar la atención de Wallapop.`, 429, 1260);
  }
  botonesUsados++;
  const id = siguienteTarea++;
  TAREAS.set(id, { t: { id, tipo, estado: 'pendiente', progreso: 'En cola', resultado: null, error: null }, inicio: Date.now(), pasos, final });
  return { tarea_id: id };
}

function negCorta(n: T.Negociacion): T.NegociacionCorta {
  const o = OPORTUNIDADES.find((x) => x.anuncio_id === n.anuncio_id);
  return {
    id: n.id,
    anuncio_id: n.anuncio_id,
    titulo: o?.titulo ?? n.anuncio?.titulo ?? '',
    foto: null,
    estado: n.estado,
    modo: n.modo,
    apertura: n.apertura,
    maximo: n.maximo,
    precio_actual: n.precio_actual,
    ultimo_mensaje: n.mensajes[n.mensajes.length - 1]?.texto ?? null,
    actualizada_en: n.actualizada_en,
  };
}

function rutaA(ruta: string): [string[], URLSearchParams] {
  const [p, q] = ruta.split('?');
  return [p.split('/').filter(Boolean).map(decodeURIComponent), new URLSearchParams(q ?? '')];
}

const CORRECCIONES: T.Correccion[] = [];

export async function responder(metodo: string, ruta: string, cuerpo: unknown): Promise<unknown> {
  await esperar(entero(90, 260));
  const [p, q] = rutaA(ruta);
  const b = (cuerpo ?? {}) as Record<string, unknown>;
  const k = `${metodo} /${p[0] ?? ''}`;

  if (k === 'GET /salud') {
    const comp = ['radar', 'seguimiento', 'motor', 'tareas', 'avisos', 'vigilante', 'api'];
    return {
      ok: false,
      actualizado_hace_seg: 42,
      componentes: comp.map((c) => {
        const mal = c === 'seguimiento';
        return {
          componente: c,
          ultimo_ok: haceMin(mal ? 47 : entero(0, 3)),
          ultimo_error: mal ? haceMin(2) : c === 'radar' ? haceMin(190) : null,
          error: mal ? 'Wallapop devolvió 429 en /api/v3/items: frenado 30 min' : c === 'radar' ? 'Timeout al leer la búsqueda «ps4» (se reintentó bien)' : null,
          retraso_seg: mal ? 2820 : entero(4, 140),
        };
      }),
    } satisfies T.Salud;
  }

  if (k === 'GET /resumen') {
    const vend = STOCK.filter((s) => s.estado === 'vendido');
    const margen = vend.reduce((s, x) => s + Number(x.precio_venta) - Number(x.precio_compra) - Number(x.coste_envio) - Number(x.coste_arreglo), 0);
    const ben = margen - (margen * 21) / 121;
    const enStock = STOCK.filter((s) => s.estado !== 'vendido').reduce((s, x) => s + Number(x.precio_compra) + Number(x.coste_envio) + Number(x.coste_arreglo), 0);
    return {
      mes: { beneficio: r2(ben), vendidos: vend.length, invertido: STOCK.reduce((s, x) => s + Number(x.precio_compra), 0) },
      capital: { en_stock: enStock, disponible: Math.max(0, 1500 - enStock) },
      hoy: { oportunidades: OPORTUNIDADES.filter((o) => Number(o.nota) >= 70).length, nuevas: OPORTUNIDADES.filter((o) => o.estado === 'nueva').length, anuncios_nuevos: 1284 },
      negociaciones_activas: NEGOCIACIONES.filter((n) => !['cerrada', 'perdida', 'cancelada'].includes(n.estado)).length,
      envios: contadoresEnvios(),
      a_la_venta: (() => {
        const xs = STOCK.filter((x) => ['fotos', 'publicado'].includes(x.estado)).map(articuloVenta);
        return { n: xs.length, valor: xs.reduce((t, x) => t + Number(x.precio_publicado ?? x.precio_sugerido ?? 0), 0) };
      })(),
      avisos_sin_leer: AVISOS.filter((a) => !a.leido).length,
      ultima_actualizacion: haceMin(2),
    } satisfies T.Resumen;
  }

  if (k === 'GET /oportunidades' && p.length === 1) {
    let xs = OPORTUNIDADES.slice();
    const estados = (q.get('estado') || 'nueva,vista').split(',');
    xs = xs.filter((o) => estados.includes(o.estado));
    if (q.get('nicho')) xs = xs.filter((o) => o.nicho === q.get('nicho'));
    const via = q.get('via');
    if (via === 'A' || via === 'B') xs = xs.filter((o) => o.via === via);
    if (q.get('min_beneficio')) xs = xs.filter((o) => Number(o.beneficio) >= Number(q.get('min_beneficio')));
    if (q.get('min_rentabilidad')) xs = xs.filter((o) => Number(o.rentabilidad) >= Number(q.get('min_rentabilidad')));
    if (q.get('max_precio')) xs = xs.filter((o) => Number(o.precio_compra) <= Number(q.get('max_precio')));
    if (q.get('riesgo')) {
      const rs = q.get('riesgo')!.split(',');
      xs = xs.filter((o) => rs.includes(o.riesgo));
    }
    if (q.get('envio') === 'true') xs = xs.filter((o) => o.envio);
    if (q.get('mano') === 'true') xs = xs.filter((o) => Number(o.distancia_km) <= 30);
    const orden = q.get('orden') || 'nota';
    const clave: Record<string, (o: T.Oportunidad) => number> = {
      nota: (o) => -Number(o.nota),
      beneficio: (o) => -Number(o.beneficio),
      rentabilidad: (o) => -Number(o.rentabilidad),
      dias: (o) => Number(o.dias_venta),
      recientes: (o) => -Date.parse(o.publicado_en ?? ''),
    };
    xs.sort((x, y) => (clave[orden] ?? clave.nota)(x) - (clave[orden] ?? clave.nota)(y));
    const off = Number(q.get('offset') || 0);
    const lim = Number(q.get('limit') || 50);
    return { total: xs.length, items: xs.slice(off, off + lim) } satisfies T.ListaOportunidades;
  }

  if (k === 'GET /oportunidades' && p.length === 2) {
    const o = OPORTUNIDADES.find((x) => x.anuncio_id === p[1]);
    if (!o) throw new FalloApi('No encuentro esa oportunidad.', 404);
    const a = ANUNCIOS.find((x) => x.id === o.anuncio_id)!;
    const comps = ANUNCIOS.filter((x) => x.ficha_id === a.ficha_id && x.id !== a.id).slice(0, 6).map((x) => ({ ...corta(x), estado: elige(['vendido', 'reservado', 'activo', 'desaparecido']) }));
    const { ficha: _f, ...an } = a;
    void _f;
    const neg = NEGOCIACIONES.find((n) => n.anuncio_id === o.anuncio_id && n.precio_acordado != null);
    return { ...o, ofertas: ofertasDe(o), precio_acordado: neg?.precio_acordado ?? null, anuncio: an, mercado: o.desglose.precio_ref ?? null, comparables: comps } satisfies T.DetalleOportunidad;
  }

  if (k === 'POST /oportunidades' && p[2] === 'accion') {
    const o = OPORTUNIDADES.find((x) => x.anuncio_id === p[1]);
    if (!o) throw new FalloApi('No encuentro esa oportunidad.', 404);
    const accion = b.accion as T.Accion;
    const precio = b.precio !== undefined ? Number(b.precio) : undefined;
    if (accion === 'descartar') {
      o.estado = 'descartada';
      return { ok: true, estado: 'descartada', negociacion_id: null };
    }
    if (accion === 'comprar') {
      const pagado = precio ?? Number(o.precio_compra);
      if (pagado > Number(AJUSTES.tope_articulo)) throw new FalloApi(`Pasa del tope por artículo (${AJUSTES.tope_articulo} €). Súbelo en Ajustes si quieres comprarlo.`, 409);
      o.estado = 'aprobada';
      const s: T.Stock = { ...STOCK[0], id: STOCK.length + 1, anuncio_id: o.anuncio_id, titulo: o.titulo, grado: o.grado, estado: 'en_camino', comprado_en: new Date().toISOString(), precio_compra: pagado, coste_envio: o.envio ? 7 : 0, coste_arreglo: 0, arreglo_id: o.arreglo_id, beneficio_estimado: o.beneficio, precio_publicado: null, publicado_en: null, vendido_en: null, precio_venta: null, minutos_reales: null, notas: null };
      STOCK.unshift(s);
      nuevoEnvio(s, 'entrada', 'pendiente');
      return { ok: true, estado: 'aprobada', stock_id: s.id, negociacion_id: null };
    }
    o.estado = 'negociando';
    const ap = accion === 'ofertar' && precio ? precio : Number(o.apertura);
    const n: T.Negociacion = {
      id: 100 + NEGOCIACIONES.length,
      anuncio_id: o.anuncio_id,
      estado: 'preparada',
      modo: 'borrador',
      apertura: ap,
      maximo: o.maximo,
      precio_actual: ap,
      precio_acordado: null,
      mensajes: [{ de: 'bot', texto: `Hola! ¿Sigue disponible? Te ofrezco ${ap} € y si te va bien lo compro hoy mismo con envío.`, en: new Date().toISOString(), enviado: false }],
      motivo_humano: null,
      creada_en: new Date().toISOString(),
      actualizada_en: new Date().toISOString(),
      anuncio: ANUNCIOS.find((x) => x.id === o.anuncio_id),
    };
    NEGOCIACIONES.unshift(n);
    return { ok: true, estado: 'negociando', negociacion_id: n.id };
  }

  if (k === 'GET /mercado' && p[1] === 'fichas' && p.length === 2) {
    const texto = sinAcentos(q.get('q') ?? '');
    const nicho = q.get('nicho');
    const items = FICHAS.filter((f) => (!nicho || f.nicho === nicho) && (!texto || sinAcentos(`${f.nombre} ${f.clave}`).includes(texto))).map((f) => ({
      id: f.id,
      nombre: f.nombre,
      nicho: f.nicho,
      clave: f.clave,
      grados: Object.fromEntries(
        (['A', 'B', 'C', 'D'] as T.Grado[]).map((g) => {
          const e = estimarSim(f, g);
          return [g, { precio: e.precio, ventas_mes: e.ventas_mes, dias_mediana: e.dias_mediana, confianza: e.confianza, activos: ANUNCIOS.filter((a) => a.ficha_id === f.id && a.grado === g).length }];
        }),
      ),
    }));
    return { items } satisfies { items: T.FichaResumen[] };
  }

  if (k === 'GET /mercado' && p[1] === 'fichas' && p.length === 3) {
    const f = FICHAS.find((x) => x.id === Number(p[2]));
    if (!f) throw new FalloApi('No encuentro esa ficha.', 404);
    const { titulos: _t, base: _b, ventas: _v, tend: _te, ...ficha } = f;
    void _t; void _b; void _v; void _te;
    return {
      ficha,
      grados: Object.fromEntries((['A', 'B', 'C', 'D'] as T.Grado[]).map((g) => [g, estimarSim(f, g)])),
      serie: serieFicha(f),
      activos: ANUNCIOS.filter((a) => a.ficha_id === f.id).map(corta),
    } satisfies T.DetalleFicha;
  }

  if (k === 'GET /mercado' && p[3] === 'ventas') {
    const f = FICHAS.find((x) => x.id === Number(p[2]));
    if (!f) throw new FalloApi('No encuentro esa ficha.', 404);
    const motivos: [string, number][] = [['vendido', 1], ['reservado_desaparecido', 0.85], ['bajada_desaparecido', 0.6], ['rapido', 0.7], ['viejo', 0.25]];
    const g = q.get('grado');
    const items: T.Venta[] = Array.from({ length: 18 }, (_, i) => {
      const gr = (g as T.Grado) || elige<T.Grado>(['A', 'B', 'B', 'C']);
      const [motivo, peso] = elige(motivos);
      const t = elige(f.titulos);
      const id = String(990_000_000 + entero(0, 9_000_000));
      return {
        anuncio_id: `wallapop:${id}`,
        titulo: t,
        precio: Math.round(f.base * FACTOR_GRADO[gr] * entre(0.86, 1.1)),
        peso: r2(peso * entre(0.92, 1)),
        motivo,
        dias: motivo === 'rapido' ? r2(entre(0.3, 2)) : motivo === 'viejo' ? entero(40, 90) : entero(2, 21),
        fecha: haceMin(60 * 24 * i * 1.6 + entero(10, 600)),
        url: `https://es.wallapop.com/item/${id}`,
        foto: null,
        grado: gr,
      };
    });
    return { items };
  }

  if (k === 'POST /actualizar') {
    const esFicha = b.tipo === 'ficha';
    const f = esFicha ? FICHAS.find((x) => x.id === Number(b.id)) : null;
    return nuevaTarea(esFicha ? 'actualizar_ficha' : 'actualizar_nicho', [
      'En cola',
      esFicha ? `Buscando «${f?.nombre ?? ''}» en Wallapop` : `Buscando novedades de ${b.id}`,
      'Revisando anuncios seguidos (14 de 31)',
      'Revisando anuncios seguidos (31 de 31)',
      'Recalculando precios',
    ], () => ({ anuncios_nuevos: entero(1, 9), revisados: 31, ventas_nuevas: entero(0, 3), oportunidades: entero(0, 2) }));
  }

  if (k === 'POST /tasar') {
    const texto = String(b.texto ?? '');
    const f = FICHAS.find((x) => sinAcentos(texto).includes(sinAcentos(x.modelo))) ?? FICHAS[0];
    return nuevaTarea('tasar', ['En cola', 'Identificando el producto', 'Buscando comparables', 'Calculando'], () => {
      const e = estimarSim(f, 'B');
      const precioSug = Math.round(Number(e.precio) * 0.72);
      return {
        identificar: { ficha_id: f.id, clave: f.clave, nombre: f.nombre, nicho: f.nicho, grado: 'B', extras: { mandos: 2 }, problemas: [], conf: 0.86 },
        estimar: e,
        precio_sugerido: precioSug,
        simular: { A: viaSim(precioSug, Math.round(Number(e.precio) * 0.97), f.nicho, null, Number(e.dias_mediana)), B: null, elegida: 'A' },
      };
    });
  }

  if (k === 'GET /tareas') return avanzarTarea(Number(p[1]));

  if (k === 'GET /limites') {
    return { botones: { usados_hora: botonesUsados, limite_hora: AJUSTES.limite_botones_hora as number }, wallapop: { tokens: 7.4, pausado_hasta: null } } satisfies T.Limites;
  }

  if (k === 'GET /negociaciones' && p.length === 1) {
    const e = q.get('estado');
    return { items: NEGOCIACIONES.filter((n) => !e || e.split(',').includes(n.estado)).map(negCorta) };
  }
  if (p[0] === 'negociaciones' && p.length >= 2) {
    const n = NEGOCIACIONES.find((x) => x.id === Number(p[1]));
    if (!n) throw new FalloApi('No encuentro esa negociación.', 404);
    const ahora = new Date().toISOString();
    if (metodo === 'POST' && p[2] === 'mensaje') {
      const de = b.de as 'pau' | 'vendedor';
      n.mensajes = n.mensajes.filter((m) => !(m.de === 'bot' && !m.enviado));
      n.mensajes.push({ de, texto: String(b.texto), en: ahora, enviado: de === 'pau' ? false : true });
      if (de === 'vendedor') {
        const sube = Math.min(Number(n.maximo), Number(n.precio_actual) + 10);
        n.precio_actual = sube;
        n.estado = 'contraoferta';
        n.mensajes.push({ de: 'bot', texto: `Entiendo. Te puedo llegar a ${sube} €, y lo recojo cuando te venga bien.`, en: ahora, enviado: false });
      }
      n.actualizada_en = ahora;
    } else if (metodo === 'POST' && p[2] === 'aprobar_mensaje') {
      n.mensajes = n.mensajes.map((m) => ({ ...m, enviado: true }));
      if (n.estado === 'preparada') n.estado = 'ofertado';
      n.actualizada_en = ahora;
    } else if (metodo === 'POST' && p[2] === 'tomar') {
      n.estado = 'humano';
      n.motivo_humano = 'Lo lleva Pau a mano';
      n.mensajes = n.mensajes.filter((m) => !(m.de === 'bot' && !m.enviado));
    } else if (metodo === 'POST' && p[2] === 'cancelar') {
      n.estado = 'cancelada';
      n.mensajes = n.mensajes.filter((m) => !(m.de === 'bot' && !m.enviado));
    }
    return { ...n, mensajes: n.mensajes.slice() };
  }

  if (k === 'GET /stock') {
    const e = q.get('estado');
    return { items: STOCK.filter((s) => !e || e.split(',').includes(s.estado)) };
  }
  if (metodo === 'POST' && p[0] === 'stock' && p.length === 3) {
    const st = STOCK.find((x) => x.id === Number(p[1]));
    if (!st) throw new FalloApi('No encuentro ese artículo.', 404);
    const precio = Number(b.precio);
    if (!(precio > 0)) throw new FalloApi('Falta el precio.', 400);
    const ahora = new Date().toISOString();
    if (p[2] === 'publicar') {
      st.estado = 'publicado';
      st.precio_publicado = precio;
      st.publicado_en = ahora;
      st.plataformas = [...(st.plataformas ?? []), { plataforma: String(b.plataforma ?? 'wallapop'), url: (b.url as string) || null, precio, desde: ahora }];
      const v = VENTA_INFO.get(st.id);
      if (v) Object.assign(v, { dias: 0, vistas: 0, fav: 0, chats: 0 });
    } else if (p[2] === 'precio') {
      st.bajadas = [...(st.bajadas ?? []), { precio, antes: st.precio_publicado, en: ahora }];
      st.precio_publicado = precio;
      const v = VENTA_INFO.get(st.id);
      if (v) v.dias = Math.min(v.dias, 3);
    } else if (p[2] === 'vendido') {
      st.estado = 'vendido';
      st.precio_venta = precio;
      st.comision = Number(b.comision ?? 0);
      st.envio_venta = Number(b.envio ?? 0);
      st.vendido_en = ahora;
      if (!b.en_mano) nuevoEnvio(st, 'salida', 'pendiente', { plazo_envio: sumarDiasHabiles(3), precio });
    } else throw new FalloApi('Acción desconocida.', 404);
    return { ...st };
  }
  if (k === 'GET /venta') {
    return { items: STOCK.filter((x) => ['fotos', 'publicado'].includes(x.estado)).map(articuloVenta) };
  }
  if (k === 'GET /envios') {
    const sentido = q.get('sentido');
    const est = q.get('estado');
    return { items: ENVIOS.filter((e) => (!sentido || e.sentido === sentido) && (!est || est.split(',').includes(e.estado))), contadores: contadoresEnvios() };
  }
  if (k === 'PATCH /envios') {
    const e = ENVIOS.find((x) => x.id === Number(p[1]));
    if (!e) throw new FalloApi('No encuentro ese envío.', 404);
    const ahora = new Date().toISOString();
    if (b.estado && b.estado !== e.estado) {
      if (b.estado === 'enviado' || b.estado === 'en_transito') e.enviado_en = e.enviado_en ?? ahora;
      if (b.estado === 'entregado') e.entregado_en = ahora;
      if (b.estado === 'confirmado') e.confirmado_en = ahora;
      if (b.estado === 'entregado' && e.sentido === 'entrada') {
        const st = STOCK.find((x) => x.id === e.stock_id);
        if (st && st.estado === 'en_camino') st.estado = 'en_casa';
      }
    }
    Object.assign(e, b);
    return { ...e };
  }
  if (k === 'POST /stock') {
    const s: T.Stock = { ...STOCK[0], ...(b as Partial<T.Stock>), id: Math.max(...STOCK.map((x) => x.id)) + 1, comprado_en: new Date().toISOString() } as T.Stock;
    STOCK.unshift(s);
    return s;
  }
  if (k === 'PATCH /stock') {
    const s = STOCK.find((x) => x.id === Number(p[1]));
    if (!s) throw new FalloApi('No encuentro ese artículo.', 404);
    Object.assign(s, b);
    return s;
  }

  if (k === 'GET /cuentas') {
    const mes = q.get('mes') || new Date().toISOString().slice(0, 7);
    const vend = STOCK.filter((s) => s.estado === 'vendido');
    const ingresos = vend.reduce((s, x) => s + Number(x.precio_venta), 0);
    const costes = vend.reduce((s, x) => s + Number(x.precio_compra) + Number(x.coste_envio) + Number(x.coste_arreglo), 0);
    const iva = r2(((ingresos - costes) * 21) / 121);
    const est = vend.reduce((s, x) => s + Number(x.beneficio_estimado), 0);
    const meses = ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'];
    return {
      mes,
      vendidos: vend.length,
      ingresos,
      costes,
      iva_rebu: iva,
      beneficio: r2(ingresos - costes - iva),
      beneficio_estimado: est,
      acierto_pct: r2(((ingresos - costes - iva) / est) * 100),
      por_nicho: [
        { nicho: 'consolas', vendidos: 2, ingresos: 112, costes: 82, beneficio: 24.8, beneficio_estimado: 33 },
        { nicho: 'moviles', vendidos: 1, ingresos: 196, costes: 155, beneficio: 33.9, beneficio_estimado: 32 },
        { nicho: 'lego', vendidos: 1, ingresos: 71, costes: 55, beneficio: 13.2, beneficio_estimado: 15 },
      ],
      por_mes: meses.map((m, i) => {
        const v = [0, 0, 3, 7, 11, vend.length][i];
        const bnf = [0, 0, 61, 184, 297, r2(ingresos - costes - iva)][i];
        return { mes: m, vendidos: v, ingresos: Math.round(bnf * 5.4), beneficio: bnf, beneficio_estimado: Math.round(bnf * entre(0.85, 1.2)), iva_rebu: r2(bnf * 0.2) };
      }),
    } satisfies T.Cuentas;
  }

  if (k === 'GET /ajustes') return { ...AJUSTES };
  if (k === 'PUT /ajustes') {
    Object.assign(AJUSTES, b);
    return { ...AJUSTES };
  }
  if (k === 'GET /arreglos') return { items: ARREGLOS.map((a) => ({ ...a })) };
  if (k === 'PATCH /arreglos') {
    const a = ARREGLOS.find((x) => x.id === p[1]);
    if (!a) throw new FalloApi('No encuentro ese arreglo.', 404);
    Object.assign(a, b);
    return { ...a };
  }

  if (k === 'GET /avisos') return { items: AVISOS.slice() };
  if (k === 'POST /avisos') {
    const a = AVISOS.find((x) => x.id === Number(p[1]));
    if (a) a.leido = true;
    return { ok: true };
  }

  if (p[0] === 'contabilidad') {
    if (metodo === 'GET' && p[1] === 'libro') {
      const desde = q.get('desde');
      const hasta = q.get('hasta');
      const tipo = q.get('tipo');
      const items = libroSim().filter((l) => (!desde || l.fecha >= desde) && (!hasta || l.fecha <= hasta) && (!tipo || l.tipo === tipo));
      const ing = items.filter((l) => l.tipo === 'ingreso');
      const gas = items.filter((l) => l.tipo === 'gasto');
      const suma = (xs: T.LineaLibro[], k: 'importe' | 'iva' | 'base') => r2(xs.reduce((s, l) => s + Number(l[k]), 0));
      return { items, totales: { ingresos: suma(ing, 'importe'), gastos: suma(gas, 'importe'), iva_repercutido: suma(ing, 'iva'), iva_soportado: suma(gas, 'iva'), resultado: r2(suma(ing, 'base') - suma(gas, 'base')) } };
    }
    if (metodo === 'GET' && p[1] === 'trimestre') return trimestreSim(Number(q.get('anio')), Number(q.get('t')));
    if (metodo === 'GET' && p[1] === 'anio') return anioSim(Number(q.get('anio')));
    if (p[1] === 'gastos') {
      if (metodo === 'GET') return { items: GASTOS.slice().sort((a, b) => b.fecha.localeCompare(a.fecha)) };
      const guardarJust = (g: T.Gasto) => {
        if (b.justificante_base64) {
          const ruta = `${g.fecha.slice(0, 4)}/${g.fecha.slice(5, 7)}/${String(b.nombre_fichero ?? `gasto-${g.id}.jpg`)}`;
          JUSTIFICANTES.set(ruta, `data:image/jpeg;base64,${b.justificante_base64}`);
          g.justificante = ruta;
        }
      };
      const limpio = Object.fromEntries(Object.entries(b).filter(([k]) => k !== 'justificante_base64' && k !== 'nombre_fichero'));
      if (metodo === 'POST') {
        if (!b.concepto || !(Number(b.importe) > 0)) throw new FalloApi('Falta el concepto o el importe.', 400);
        const g: T.Gasto = { id: siguienteGasto++, fecha: new Date().toISOString().slice(0, 10), categoria: 'otros', iva_soportado: 0, deducible: true, stock_id: null, proveedor: null, justificante: null, notas: null, concepto: '', importe: 0, ...limpio, creado_en: new Date().toISOString() } as T.Gasto;
        guardarJust(g);
        GASTOS.unshift(g);
        return g;
      }
      const g = GASTOS.find((x) => x.id === Number(p[2]));
      if (!g) throw new FalloApi('No encuentro ese gasto.', 404);
      if (metodo === 'PATCH') {
        Object.assign(g, limpio);
        guardarJust(g);
        return { ...g };
      }
      if (metodo === 'DELETE') {
        GASTOS.splice(GASTOS.indexOf(g), 1);
        return { ok: true };
      }
    }
  }

  if (k === 'GET /asistente') return { mensajes: [] };

  if (k === 'GET /correcciones') {
    const xs = CORRECCIONES.filter((c) => q.get('deshechas') === 'true' || c.aplicada);
    return { total: xs.length, items: xs };
  }
  if (k === 'POST /correcciones') {
    const c: T.Correccion = {
      id: CORRECCIONES.length + 1, quien: 'pau', creada_en: new Date().toISOString(), anuncio_id: (b.anuncio_id as string) ?? null,
      tipo: b.tipo as T.TipoCorreccion, valor: (b.valor as T.Correccion['valor']) ?? {}, motivo: (b.motivo as string) ?? null,
      aplicada: true, deshecha_en: null, titulo: OPORTUNIDADES.find((o) => o.anuncio_id === b.anuncio_id)?.titulo ?? null,
      foto: null, url: null, precio: null, ficha_id: null, ficha_nombre: null, grado: null,
      caduca_en: b.tipo === 'precio_ficha' ? new Date(Date.now() + 30 * 86400_000).toISOString() : null, caducada: false, aprendidos: 0,
    };
    CORRECCIONES.unshift(c);
    return { ok: true, correccion: c };
  }
  if (k === 'DELETE /correcciones') {
    const c = CORRECCIONES.find((x) => x.id === Number(p[1]));
    if (!c) throw new FalloApi('La corrección no existe', 404);
    c.aplicada = false;
    c.deshecha_en = new Date().toISOString();
    return { ok: true, correccion: c };
  }

  throw new FalloApi(`Ruta simulada sin respuesta: ${metodo} ${ruta}`, 404);
}

export async function asistenteSimulado(
  cuerpo: { conversacion?: string; mensaje: string; foto_base64?: string },
  alEvento: (e: T.EventoAsistente) => void,
  senal?: AbortSignal,
) {
  const top = OPORTUNIDADES.slice().sort((a, b) => Number(b.nota) - Number(a.nota)).slice(0, 3);
  await esperar(400);
  alEvento({ tipo: 'herramienta', nombre: cuerpo.foto_base64 ? 'identificar_foto' : 'buscar_oportunidades' });
  await esperar(700);
  const texto = cuerpo.foto_base64
    ? 'En la foto veo una **Nintendo Switch OLED** blanca con los joycon puestos. Por el aspecto la pondría en grado B. Ahora mismo se vende a unos 225 € (rango 207–248 €, 26 ventas al mes). Si la consigues por 165 € o menos sale a cuenta.'
    : `Hoy las tres mejores son:\n\n1. ${top[0].titulo}: piden ${top[0].precio_compra} €, beneficio estimado ${top[0].beneficio} €.\n2. ${top[1].titulo}: piden ${top[1].precio_compra} €, beneficio ${top[1].beneficio} €.\n3. ${top[2].titulo}: piden ${top[2].precio_compra} €, beneficio ${top[2].beneficio} €.\n\nLa primera tiene confianza alta y se vende en menos de una semana; yo empezaría por ahí ofreciendo ${top[0].apertura} €.`;
  for (const trozo of texto.match(/.{1,6}/gs) ?? []) {
    if (senal?.aborted) return;
    alEvento({ tipo: 'texto', delta: trozo });
    await esperar(22);
  }
  alEvento({ tipo: 'fin', conversacion: cuerpo.conversacion ?? '6f1c3d0a-8a52-4c7e-9a8e-2f5a4b7d9c11' });
}
