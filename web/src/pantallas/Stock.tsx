import { useState } from 'react';
import { api } from '../api/cliente';
import type { EstadoStock, Stock as TStock } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, textoError, useTostada } from '../componentes/Comunes';
import { SelloGrado } from '../componentes/Piezas';
import { ESTADOS_STOCK, euros, eurosSigno, haceCuanto, num } from '../util/formato';
import { useDatos } from '../util/useDatos';

const ORDEN: EstadoStock[] = ['en_camino', 'en_casa', 'arreglando', 'fotos', 'publicado', 'vendido'];
const OTROS: EstadoStock[] = ['devuelto', 'perdido'];

export function costeTotal(s: TStock) {
  return (num(s.precio_compra) ?? 0) + (num(s.coste_envio) ?? 0) + (num(s.coste_arreglo) ?? 0);
}
/** Beneficio real (vendido) o el que saldría vendiendo al precio publicado, ya sin IVA REBU. */
export function margenReal(s: TStock): number | null {
  const venta = num(s.precio_venta) ?? (s.estado === 'vendido' ? null : num(s.precio_publicado));
  if (venta === null) return null;
  const margen = venta - (num(s.comision) ?? 0) - (num(s.envio_venta) ?? 0) - costeTotal(s);
  // Igual que la estimación: se resta el IVA REBU (21/121 del margen positivo).
  return margen > 0 ? margen - (margen * 21) / 121 : margen;
}

export function Stock() {
  const tostada = useTostada();
  const d = useDatos(() => api.stock(), []);
  const [estado, setEstado] = useState<EstadoStock | 'todo'>('todo');
  const [editando, setEditando] = useState<TStock | 'nuevo' | null>(null);
  const items = d.datos?.items ?? [];
  const visibles = items.filter((s) => estado === 'todo' || s.estado === estado);
  const enStock = items.filter((s) => !['vendido', 'devuelto', 'perdido'].includes(s.estado));
  const vendidos = items.filter((s) => s.estado === 'vendido');
  const realVend = vendidos.reduce((t, s) => t + (margenReal(s) ?? 0), 0);
  const estVend = vendidos.reduce((t, s) => t + (num(s.beneficio_estimado) ?? 0), 0);

  async function guardar(datos: Partial<TStock>, sid?: number) {
    try {
      const r = sid ? await api.editarStock(sid, datos) : await api.crearStock(datos);
      d.poner({ items: sid ? items.map((x) => (x.id === sid ? r : x)) : [r, ...items] });
      setEditando(null);
      tostada(sid ? 'Guardado' : 'Añadido al stock');
    } catch (e) {
      tostada(textoError(e), true);
    }
  }

  return (
    <div className="pagina">
      <Cabecera titulo="Stock" sub="Lo que has comprado, desde que llega hasta que se vende">
        <button className="boton primario" onClick={() => setEditando('nuevo')}>Añadir artículo</button>
      </Cabecera>

      {d.datos && (
        <div className="cifras" style={{ marginBottom: 14 }}>
          <div><div className="valor">{enStock.length}</div><div className="rotulo">artículos en stock</div></div>
          <div><div className="valor">{euros(enStock.reduce((t, s) => t + costeTotal(s), 0))}</div><div className="rotulo">dinero metido</div></div>
          <div><div className={`valor ${realVend >= 0 ? 'gana' : 'pierde'}`}>{eurosSigno(realVend)}</div><div className="rotulo">ganado en {vendidos.length} vendidos</div></div>
          <div><div className="valor">{eurosSigno(realVend - estVend)}</div><div className="rotulo">frente a lo estimado ({euros(estVend)})</div></div>
        </div>
      )}

      <div className="segmentos" role="group" aria-label="Estado" style={{ marginBottom: 12 }}>
        <button aria-pressed={estado === 'todo'} onClick={() => setEstado('todo')}>Todo<span className="n">{items.length}</span></button>
        {[...ORDEN, ...OTROS].map((e) => {
          const n = items.filter((s) => s.estado === e).length;
          if (!n && OTROS.includes(e)) return null;
          return (
            <button key={e} aria-pressed={estado === e} onClick={() => setEstado(e)}>
              {ESTADOS_STOCK[e]}<span className="n">{n}</span>
            </button>
          );
        })}
      </div>

      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!d.datos && !d.error && <Cargando alto={80} filas={4} />}
      {d.datos && visibles.length === 0 && (
        <Vacio titulo={estado === 'todo' ? 'El stock está vacío' : `Nada en «${ESTADOS_STOCK[estado]}»`}>
          <span>Al aprobar una compra entra aquí sola como «en camino». También puedes añadirlo a mano.</span>
        </Vacio>
      )}

      <div className="lista-ops">
        {visibles.map((s) => {
          const real = margenReal(s);
          const est = num(s.beneficio_estimado);
          const vendido = s.estado === 'vendido';
          return (
            <button key={s.id} className="art" onClick={() => setEditando(s)}>
              <div className="fila separa" style={{ flexWrap: 'nowrap' }}>
                <div className="fila" style={{ gap: 8, flexWrap: 'nowrap', minWidth: 0 }}>
                  <SelloGrado grado={s.grado} />
                  <b style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.titulo}</b>
                </div>
                <span className={`chip ${vendido ? 'buena' : ''}`}>{ESTADOS_STOCK[s.estado]}</span>
              </div>
              <div className="margenes">
                <span>Coste <b>{euros(costeTotal(s))}</b></span>
                {num(s.precio_publicado) !== null && !vendido && <span>Publicado a <b>{euros(s.precio_publicado)}</b></span>}
                {vendido && <span>Vendido a <b>{euros(s.precio_venta)}</b></span>}
              </div>
              <div className="margenes">
                <span>Estimado <b>{eurosSigno(est)}</b></span>
                {real !== null && (
                  <span>
                    {vendido ? 'Real' : 'Si se vende a ese precio'}{' '}
                    <b className={real < 0 ? 'pierde' : 'gana'}>{eurosSigno(real)}</b>
                  </span>
                )}
              </div>
              <div className="mini tenue">
                Comprado {haceCuanto(s.comprado_en)}
                {s.arreglo_id ? `, arreglo: ${s.arreglo_id.replace(/_/g, ' ')}` : ''}
                {s.notas ? `. ${s.notas}` : ''}
              </div>
            </button>
          );
        })}
      </div>

      <Hoja titulo={editando === 'nuevo' ? 'Añadir artículo' : 'Editar artículo'} abierta={editando !== null} cerrar={() => setEditando(null)}>
        {editando !== null && (
          <FormStock key={editando === 'nuevo' ? 'nuevo' : editando.id} s={editando === 'nuevo' ? null : editando} guardar={guardar} />
        )}
      </Hoja>
    </div>
  );
}

type Campos = Record<string, string>;
const NUMERICOS = ['precio_compra', 'coste_envio', 'coste_arreglo', 'minutos_reales', 'beneficio_estimado', 'precio_publicado', 'precio_venta', 'comision', 'envio_venta'];

function FormStock({ s, guardar }: { s: TStock | null; guardar: (d: Partial<TStock>, id?: number) => Promise<void> }) {
  const inicial: Campos = {
    titulo: s?.titulo ?? '',
    grado: s?.grado ?? '',
    estado: s?.estado ?? 'en_casa',
    notas: s?.notas ?? '',
    arreglo_id: s?.arreglo_id ?? '',
    ...Object.fromEntries(NUMERICOS.map((k) => [k, num((s as unknown as Record<string, number>)?.[k]) === null ? '' : String(num((s as unknown as Record<string, number>)[k]))])),
  };
  const [c, setC] = useState<Campos>(inicial);
  const [error, setError] = useState('');
  const [guardando, setGuardando] = useState(false);
  const poner = (k: string) => (e: { target: { value: string } }) => setC((x) => ({ ...x, [k]: e.target.value }));
  const siguiente = s ? ORDEN[ORDEN.indexOf(s.estado) + 1] : undefined;

  async function enviar(extra?: Partial<Campos>) {
    const v = { ...c, ...extra } as Campos;
    if (!v.titulo.trim()) return setError('Pon un título.');
    if (v.precio_compra === '' || !Number.isFinite(Number(v.precio_compra.replace(',', '.')))) return setError('Pon lo que pagaste.');
    const datos: Record<string, unknown> = {};
    for (const [k, val] of Object.entries(v)) {
      if (NUMERICOS.includes(k)) {
        const n = val === '' ? null : Number(val.replace(',', '.'));
        if (n !== null && !Number.isFinite(n)) return setError(`«${val}» no es un número.`);
        datos[k] = n;
      } else datos[k] = val === '' ? null : val;
    }
    for (const k of ['coste_envio', 'coste_arreglo', 'comision', 'envio_venta']) if (datos[k] === null) datos[k] = 0;
    if (v.estado === 'vendido' && !s?.vendido_en) datos.vendido_en = new Date().toISOString();
    if (v.estado === 'publicado' && !s?.publicado_en) datos.publicado_en = new Date().toISOString();
    // En una edición solo se manda lo que cambia.
    const envio = s ? Object.fromEntries(Object.entries(datos).filter(([k, val]) => (s as unknown as Record<string, unknown>)[k] !== val && !(num((s as unknown as Record<string, number>)[k]) === val))) : datos;
    setError('');
    setGuardando(true);
    await guardar(envio as Partial<TStock>, s?.id);
    setGuardando(false);
  }

  const campoNum = (k: string, t: string, u = '€') => (
    <label className="campo">
      <span>{t}</span>
      <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={c[k]} onChange={poner(k)} /><em>{u}</em></div>
    </label>
  );

  return (
    <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
      {siguiente && (
        <button type="button" className="boton ancho" disabled={guardando} onClick={() => enviar({ estado: siguiente })}>
          Pasar a «{ESTADOS_STOCK[siguiente]}»
        </button>
      )}
      <label className="campo"><span>Título</span><input className="entrada" value={c.titulo} onChange={poner('titulo')} placeholder="PS5 Digital + 1 mando" /></label>
      <div className="rejilla dos">
        <label className="campo">
          <span>Estado</span>
          <select className="entrada" value={c.estado} onChange={poner('estado')}>
            {[...ORDEN, ...OTROS].map((e) => <option key={e} value={e}>{ESTADOS_STOCK[e]}</option>)}
          </select>
        </label>
        <label className="campo">
          <span>Grado</span>
          <select className="entrada" value={c.grado} onChange={poner('grado')}>
            <option value="">Sin grado</option>
            {['A', 'B', 'C', 'D'].map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
        </label>
      </div>
      <div className="rejilla tres">
        {campoNum('precio_compra', 'Pagado')}
        {campoNum('coste_envio', 'Envío de compra')}
        {campoNum('coste_arreglo', 'Arreglo')}
      </div>
      <div className="rejilla tres">
        {campoNum('beneficio_estimado', 'Beneficio estimado')}
        {campoNum('precio_publicado', 'Publicado a')}
        {campoNum('minutos_reales', 'Minutos de arreglo', 'min')}
      </div>
      <div className="rejilla tres">
        {campoNum('precio_venta', 'Vendido a')}
        {campoNum('comision', 'Comisión')}
        {campoNum('envio_venta', 'Envío de venta')}
      </div>
      <label className="campo"><span>Notas</span><textarea className="entrada" rows={2} value={c.notas} onChange={poner('notas')} /></label>
      {error && <div className="aviso-error">{error}</div>}
      <button className="boton primario" disabled={guardando}>{guardando && <span className="girando" />} {s ? 'Guardar cambios' : 'Añadir al stock'}</button>
    </form>
  );
}
