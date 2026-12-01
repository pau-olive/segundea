import { useEffect, useState } from 'react';
import { api, MODO_SIMULADO, sesion } from '../api/cliente';
import type { Ajustes as TAjustes, Arreglo } from '../api/tipos';
import { CajaError, Cabecera, Cargando, textoError, useTostada } from '../componentes/Comunes';
import { nombreNicho, num, pct } from '../util/formato';
import { useDatos } from '../util/useDatos';

type Tipo = 'euros' | 'pct' | 'numero' | 'bool' | 'lista' | 'zona' | 'por_nicho' | 'modo';
interface Meta {
  nombre: string;
  explica: string;
  tipo: Tipo;
  unidad?: string;
  peligro?: (v: unknown) => string | null;
}

const META: Record<string, Meta> = {
  nichos: { nombre: 'Nichos que vigila el radar', explica: 'Las categorías de producto en las que se buscan chollos.', tipo: 'lista' },
  zona: { nombre: 'Tu zona', explica: 'Desde dónde se calculan las distancias. «En mano» es lo que está dentro del radio.', tipo: 'zona' },
  beneficio_min: { nombre: 'Beneficio mínimo', explica: 'Por debajo de esto no sale como oportunidad (vía A, tal cual).', tipo: 'euros' },
  beneficio_min_arreglo: { nombre: 'Beneficio mínimo con arreglo', explica: 'Lo mismo para la vía B: si hay que arreglarlo, que compense más.', tipo: 'euros' },
  rentabilidad_min: { nombre: 'Rentabilidad mínima', explica: 'Beneficio dividido entre lo que inviertes. Un 20 % es ganar 20 € por cada 100 €.', tipo: 'pct' },
  aviso_nota_min: { nombre: 'Nota para avisarte', explica: 'Te llega un aviso al móvil cuando una oportunidad pasa de esta nota (0 a 100).', tipo: 'numero', unidad: '/100' },
  presupuesto_mes: { nombre: 'Presupuesto al mes', explica: 'Dinero máximo metido en stock a la vez.', tipo: 'euros' },
  tope_articulo: { nombre: 'Tope por artículo', explica: 'No se aprueba ninguna compra por encima de esto.', tipo: 'euros' },
  gasto_max_dia: { nombre: 'Gasto máximo al día', explica: 'Suma de compras aprobadas en un mismo día.', tipo: 'euros' },
  euro_hora: { nombre: 'Lo que vale tu hora', explica: 'Se resta del beneficio por el tiempo de limpiar, arreglar, fotografiar y enviar.', tipo: 'euros', unidad: '€/h' },
  comision_venta_pct: { nombre: 'Comisión al vender', explica: 'En Wallapop la protección la paga el comprador; súbelo si vendes donde cobran.', tipo: 'pct' },
  envio_medio: { nombre: 'Envío medio por nicho', explica: 'Lo que suele costar que te lo manden, por tipo de producto.', tipo: 'por_nicho' },
  perdidas_pct: { nombre: 'Margen para imprevistos', explica: 'Parte del margen que se reserva por devoluciones, regateos y sorpresas.', tipo: 'pct' },
  iva_rebu: { nombre: 'Restar IVA REBU', explica: 'Régimen de bienes usados: se paga el 21 % del margen (21/121 de la diferencia entre venta y compra).', tipo: 'bool' },
  arreglo_max_coste: { nombre: 'Coste máximo de un arreglo', explica: 'Solo arreglos baratos: pieza por debajo de esto.', tipo: 'euros' },
  arreglo_max_min: { nombre: 'Tiempo máximo de un arreglo', explica: 'Y que no lleven más de estos minutos. Nada de soldar.', tipo: 'numero', unidad: 'min' },
  negociador_modo: {
    nombre: 'Cómo negocia el bot',
    explica: '«Borrador»: prepara los mensajes y no envía nada. «Lo que apruebo»: envía solo lo que tú apruebas. «Automático»: los envía solo.',
    tipo: 'modo',
    peligro: (v) => (v === 'auto' ? 'En automático el bot escribe a vendedores sin preguntarte.' : null),
  },
  compra_auto: {
    nombre: 'Compra automática',
    explica: 'Si está apagada, nunca se compra nada sin tu visto bueno.',
    tipo: 'bool',
    peligro: (v) => (v === true ? 'Encendida: se podría comprar sin tu visto bueno dentro de los topes.' : null),
  },
  chats_nuevos_dia: { nombre: 'Chats nuevos al día', explica: 'Cuántos vendedores nuevos como mucho contacta el negociador en un día.', tipo: 'numero' },
  limite_botones_hora: { nombre: 'Botones por hora', explica: '«Actualizar ahora» y «Tasar» que puedes pulsar en una hora, para no levantar sospechas en Wallapop.', tipo: 'numero' },
  ia_activa: {
    nombre: 'Usar IA de pago',
    explica: 'Claude (Haiku/Opus) para entender anuncios dudosos y para el asistente. Sin ella todo funciona con reglas.',
    tipo: 'bool',
    peligro: (v) => (v === true ? 'Tiene coste por uso. Necesita la clave ANTHROPIC_API_KEY en el servidor.' : null),
  },
};

const GRUPOS: [string, string[]][] = [
  ['Qué buscar', ['nichos', 'zona']],
  ['Cuándo es un chollo', ['beneficio_min', 'beneficio_min_arreglo', 'rentabilidad_min', 'aviso_nota_min']],
  ['Dinero', ['presupuesto_mes', 'tope_articulo', 'gasto_max_dia']],
  ['Costes que se restan', ['euro_hora', 'envio_medio', 'comision_venta_pct', 'perdidas_pct', 'iva_rebu']],
  ['Límites de los arreglos', ['arreglo_max_coste', 'arreglo_max_min']],
  ['Lo que hace solo', ['negociador_modo', 'compra_auto', 'chats_nuevos_dia', 'limite_botones_hora', 'ia_activa']],
];

const igual = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function Ajustes() {
  const tostada = useTostada();
  const d = useDatos(() => api.ajustes(), []);
  const [borrador, setBorrador] = useState<TAjustes>({});
  const [guardando, setGuardando] = useState(false);
  useEffect(() => {
    if (d.datos) setBorrador(d.datos);
  }, [d.datos]);

  const cambiados = d.datos ? Object.keys(borrador).filter((k) => !igual(borrador[k], d.datos![k])) : [];
  const poner = (k: string, v: unknown) => setBorrador((b) => ({ ...b, [k]: v }));

  async function guardar() {
    setGuardando(true);
    try {
      const r = await api.guardarAjustes(Object.fromEntries(cambiados.map((k) => [k, borrador[k]])));
      d.poner(r && typeof r === 'object' && Object.keys(r).length ? { ...d.datos, ...r } : { ...d.datos, ...borrador });
      tostada('Ajustes guardados');
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setGuardando(false);
    }
  }

  const conocidas = new Set(GRUPOS.flatMap(([, ks]) => ks));
  const otras = Object.keys(borrador).filter((k) => !conocidas.has(k));

  return (
    <div className="pagina estrecha">
      <Cabecera titulo="Ajustes" sub="Cómo decide Segundea qué es un chollo y qué hace por su cuenta" />
      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!d.datos && !d.error && <Cargando alto={220} filas={2} />}
      {d.datos &&
        [...GRUPOS, ...(otras.length ? ([['Otros', otras]] as [string, string[]][]) : [])].map(([titulo, claves]) => {
          const presentes = claves.filter((k) => k in borrador);
          if (!presentes.length) return null;
          return (
            <section key={titulo} className="seccion">
              <h2>{titulo}</h2>
              <div className="bloque" style={{ padding: '2px 16px' }}>
                {presentes.map((k) => (
                  <FilaAjuste key={k} clave={k} valor={borrador[k]} cambiado={cambiados.includes(k)} poner={(v) => poner(k, v)} nichos={(borrador.nichos as string[]) ?? []} />
                ))}
              </div>
              {titulo === 'Límites de los arreglos' && <Arreglos maxCoste={num(borrador.arreglo_max_coste as number)} maxMin={num(borrador.arreglo_max_min as number)} />}
            </section>
          );
        })}

      {cambiados.length > 0 && (
        <div className="barra-guardar" role="region" aria-label="Cambios sin guardar">
          <span>{cambiados.length === 1 ? '1 cambio sin guardar' : `${cambiados.length} cambios sin guardar`}</span>
          <div className="fila">
            <button className="boton peq plano" style={{ color: 'inherit' }} onClick={() => setBorrador(d.datos!)}>Deshacer</button>
            <button className="boton peq" disabled={guardando} onClick={guardar}>{guardando && <span className="girando" />} Guardar</button>
          </div>
        </div>
      )}

      <section className="seccion">
        <h2>Sesión</h2>
        <div className="bloque fila separa">
          <span className="secundario pequeno">{MODO_SIMULADO ? 'Modo simulado' : sesion.url ? `API: ${sesion.url}` : 'API de este mismo servidor'}</span>
          <button className="boton peq" onClick={() => { sesion.salir(); window.location.hash = '#/entrar'; }}>Salir</button>
        </div>
      </section>
    </div>
  );
}

function FilaAjuste({ clave, valor, cambiado, poner, nichos }: { clave: string; valor: unknown; cambiado: boolean; poner: (v: unknown) => void; nichos: string[] }) {
  const m = META[clave] ?? { nombre: clave.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), explica: '', tipo: tipoAdivinado(valor) };
  const aviso = m.peligro?.(valor) ?? null;
  const ancho = ['zona', 'por_nicho', 'lista'].includes(m.tipo);
  const id = `aj-${clave}`;
  return (
    <div className={`ajuste${ancho ? ' ancho' : ''}${cambiado ? ' cambiado' : ''}`}>
      <div>
        <label className="nombre" htmlFor={id}>{m.nombre}</label>
        {m.explica && <div className="explica">{m.explica}</div>}
        {aviso && <div className="pierde pequeno" style={{ marginTop: 4, fontWeight: 600 }}>{aviso}</div>}
      </div>
      <div className="control">
        <Control id={id} tipo={m.tipo} unidad={m.unidad} valor={valor} poner={poner} nichos={nichos} />
      </div>
    </div>
  );
}

function tipoAdivinado(v: unknown): Tipo {
  if (typeof v === 'boolean') return 'bool';
  if (typeof v === 'number') return 'numero';
  if (Array.isArray(v)) return 'lista';
  return 'numero';
}

function CampoNumero({ id, valor, poner, unidad, factor = 1, ancho = 160 }: { id: string; valor: unknown; poner: (v: number) => void; unidad?: string; factor?: number; ancho?: number | string }) {
  const externo = num(valor as number);
  const [texto, setTexto] = useState(externo === null ? '' : String(parseFloat((externo * factor).toPrecision(10))).replace('.', ','));
  useEffect(() => {
    const n = Number(texto.replace(',', '.'));
    if (externo !== null && Math.abs(n / factor - externo) > 1e-9) setTexto(String(parseFloat((externo * factor).toPrecision(10))).replace('.', ','));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externo]);
  const n = Number(texto.replace(',', '.'));
  const mal = texto !== '' && !Number.isFinite(n);
  return (
    <div className="entrada-con-unidad" style={{ width: ancho, maxWidth: '100%' }}>
      <input
        id={id}
        className="entrada cifra"
        inputMode="decimal"
        value={texto}
        aria-invalid={mal}
        style={mal ? { borderColor: 'var(--pierde)' } : undefined}
        onChange={(e) => {
          setTexto(e.target.value);
          const v = Number(e.target.value.replace(',', '.'));
          if (e.target.value !== '' && Number.isFinite(v)) poner(Math.round((v / factor) * 10000) / 10000);
        }}
      />
      {unidad && <em>{unidad}</em>}
    </div>
  );
}

function Control({ id, tipo, unidad, valor, poner, nichos }: { id: string; tipo: Tipo; unidad?: string; valor: unknown; poner: (v: unknown) => void; nichos: string[] }) {
  if (tipo === 'bool') return <input id={id} type="checkbox" className="interruptor" checked={valor === true} onChange={(e) => poner(e.target.checked)} />;
  if (tipo === 'euros') return <CampoNumero id={id} valor={valor} poner={poner} unidad={unidad ?? '€'} />;
  if (tipo === 'pct') return <CampoNumero id={id} valor={valor} poner={poner} unidad="%" factor={100} />;
  if (tipo === 'numero') return <CampoNumero id={id} valor={valor} poner={poner} unidad={unidad} />;
  if (tipo === 'modo')
    return (
      <div className="segmentos" role="group" id={id}>
        <button aria-pressed={valor === 'borrador'} onClick={() => poner('borrador')}>Borrador</button>
        <button aria-pressed={valor === 'aprobado'} onClick={() => poner('aprobado')}>Lo que apruebo</button>
        <button aria-pressed={valor === 'auto'} onClick={() => poner('auto')}>Automático</button>
      </div>
    );
  if (tipo === 'lista') return <ListaNichos id={id} valor={(valor as string[]) ?? []} poner={poner} />;
  if (tipo === 'por_nicho') {
    const obj = (valor ?? {}) as Record<string, number>;
    const claves = Array.from(new Set([...nichos, ...Object.keys(obj)]));
    return (
      <div className="rejilla" style={{ width: '100%', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        {claves.map((n) => (
          <label key={n} className="campo">
            <span>{nombreNicho(n)}</span>
            <CampoNumero ancho="100%" id={`${id}-${n}`} valor={obj[n]} unidad="€" poner={(v) => poner({ ...obj, [n]: v })} />
          </label>
        ))}
      </div>
    );
  }
  if (tipo === 'zona') {
    const z = (valor ?? {}) as Record<string, unknown>;
    return (
      <div className="pila" style={{ width: '100%', gap: 12 }}>
        <div className="rejilla tres">
          <label className="campo"><span>Ciudad</span><input id={id} className="entrada" value={String(z.ciudad ?? '')} onChange={(e) => poner({ ...z, ciudad: e.target.value })} /></label>
          <label className="campo"><span>Radio en mano</span><CampoNumero ancho="100%" id={`${id}-r`} valor={z.radio_km_mano} unidad="km" poner={(v) => poner({ ...z, radio_km_mano: v })} /></label>
          <div className="campo">
            <span>Coordenadas</span>
            <div className="fila" style={{ flexWrap: 'nowrap' }}>
              <CampoNumero ancho="100%" id={`${id}-lat`} valor={z.lat} poner={(v) => poner({ ...z, lat: v })} />
              <CampoNumero ancho="100%" id={`${id}-lon`} valor={z.lon} poner={(v) => poner({ ...z, lon: v })} />
            </div>
          </div>
        </div>
        <label className="casilla">
          <input type="checkbox" checked={z.toda_espana_envio === true} onChange={(e) => poner({ ...z, toda_espana_envio: e.target.checked })} />
          <span>Buscar también en toda España si tiene envío</span>
        </label>
      </div>
    );
  }
  return null;
}

function ListaNichos({ id, valor, poner }: { id: string; valor: string[]; poner: (v: string[]) => void }) {
  const [nuevo, setNuevo] = useState('');
  return (
    <div className="pila" style={{ width: '100%' }}>
      <div className="fila" style={{ gap: 6 }}>
        {valor.map((n) => (
          <button key={n} type="button" className="filtro-activo" onClick={() => poner(valor.filter((x) => x !== n))} aria-label={`Quitar ${n}`}>
            {nombreNicho(n)} <span aria-hidden="true">✕</span>
          </button>
        ))}
      </div>
      <form className="fila" onSubmit={(e) => { e.preventDefault(); const v = nuevo.trim().toLowerCase(); if (v && !valor.includes(v)) poner([...valor, v]); setNuevo(''); }}>
        <input id={id} className="entrada" style={{ maxWidth: 220 }} value={nuevo} onChange={(e) => setNuevo(e.target.value)} placeholder="Nuevo nicho" />
        <button className="boton peq" disabled={!nuevo.trim()}>Añadir</button>
      </form>
    </div>
  );
}

function Arreglos({ maxCoste, maxMin }: { maxCoste: number | null; maxMin: number | null }) {
  const tostada = useTostada();
  const d = useDatos(() => api.arreglos(), []);
  const sabe = (d.datos ?? []).filter((a) => a.se_hacer && a.activo).length;

  async function cambiar(a: Arreglo, cambios: Partial<Arreglo>) {
    const antes = d.datos ?? [];
    d.poner(antes.map((x) => (x.id === a.id ? { ...x, ...cambios } : x)));
    try {
      const r = await api.editarArreglo(a.id, cambios);
      if (r && typeof r === 'object' && 'id' in r) d.poner((antes).map((x) => (x.id === a.id ? { ...x, ...r } : x)));
    } catch (e) {
      d.poner(antes);
      tostada(textoError(e), true);
    }
  }

  return (
    <div className="bloque" style={{ marginTop: 12, padding: '4px 16px' }}>
      <div className="fila separa" style={{ padding: '12px 0 4px' }}>
        <h3>Arreglos</h3>
        <span className="tenue pequeno">{sabe} que sabes hacer</span>
      </div>
      {d.datos && sabe === 0 && <div className="aviso-ojo" style={{ margin: '6px 0' }}>No has marcado ninguno: la vía B se sigue calculando, pero sale como «arreglo que no sabes hacer».</div>}
      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!d.datos && !d.error && <Cargando alto={60} filas={3} />}
      {d.datos?.map((a) => {
        const caro = maxCoste !== null && (num(a.coste_pieza) ?? 0) > maxCoste;
        const largo = maxMin !== null && (num(a.minutos) ?? 0) > maxMin;
        return (
          <div key={a.id} className="arreglo" style={{ opacity: a.activo ? 1 : 0.6 }}>
            <div>
              <label className="casilla">
                <input type="checkbox" checked={a.se_hacer} onChange={(e) => cambiar(a, { se_hacer: e.target.checked })} />
                <span>
                  <b>{a.nombre}</b>
                  <span className="secundario pequeno" style={{ display: 'block' }}>
                    Sé hacerlo. {a.nichos.map(nombreNicho).join(', ')}
                    {a.grado_desde && a.grado_hasta ? `, de grado ${a.grado_desde} a ${a.grado_hasta}` : ''}, sale bien el {pct(a.exito)}.
                  </span>
                </span>
              </label>
              {(caro || largo) && <div className="pierde mini" style={{ marginLeft: 30, marginTop: 4 }}>Fuera de los límites de arriba: no se usará.</div>}
            </div>
            <div className="arreglo-datos">
              <label className="campo"><span>Pieza</span><CampoNumero id={`ar-${a.id}-c`} valor={a.coste_pieza} ancho="100%" unidad="€" poner={(v) => cambiarConPausa(a.id, 'coste_pieza', v, cambiar, a)} /></label>
              <label className="campo"><span>Tiempo</span><CampoNumero id={`ar-${a.id}-m`} valor={a.minutos} ancho="100%" unidad="min" poner={(v) => cambiarConPausa(a.id, 'minutos', v, cambiar, a)} /></label>
              <label className="campo"><span>Activo</span><input type="checkbox" className="interruptor" style={{ marginTop: 8 }} checked={a.activo} onChange={(e) => cambiar(a, { activo: e.target.checked })} /></label>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// Los números se guardan al dejar de escribir (no en cada tecla).
const pausas = new Map<string, number>();
function cambiarConPausa(id: string, campo: 'coste_pieza' | 'minutos', v: number, cambiar: (a: Arreglo, c: Partial<Arreglo>) => void, a: Arreglo) {
  const k = `${id}:${campo}`;
  window.clearTimeout(pausas.get(k));
  pausas.set(k, window.setTimeout(() => cambiar(a, { [campo]: v }), 700));
}
