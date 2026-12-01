import { BotonCorregir } from '../componentes/Corregir';
import { BotonListaBase } from '../componentes/ListaBase';
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, type FiltrosOportunidades } from '../api/cliente';
import type { Oportunidad } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, useTostada } from '../componentes/Comunes';
import { HojaComprar, HojaOfertar, useOfertas } from '../componentes/Ofertar';
import { Foto } from '../componentes/Foto';
import { IcFiltro } from '../componentes/Iconos';
import { Banderas, Etiqueta, Nota, SelloGrado } from '../componentes/Piezas';
import { dias, euros, haceCuanto, n1, nombreNicho, num, pct, textoVendedor, vendedorDudoso } from '../util/formato';
import { useAhora } from '../util/useDatos';

const ORDENES = [
  ['beneficio', 'Más beneficio'],
  ['nota', 'Mejor nota'],
  ['rentabilidad', 'Más rentable'],
  ['dias', 'Se vende antes'],
  ['recientes', 'Más recientes'],
] as const;
const POR_PAGINA = 30;

function leerFiltros(p: URLSearchParams): FiltrosOportunidades {
  const n = (k: string) => (p.get(k) ? Number(p.get(k)) : undefined);
  return {
    orden: (p.get('orden') as FiltrosOportunidades['orden']) || 'beneficio',
    nicho: p.get('nicho') || undefined,
    via: (p.get('via') as 'A' | 'B') || undefined,
    min_beneficio: n('min_beneficio'),
    min_rentabilidad: n('min_rentabilidad'),
    max_precio: n('max_precio'),
    riesgo: p.get('riesgo') || undefined,
    envio: p.get('envio') === 'true' ? true : undefined,
    mano: p.get('mano') === 'true' ? true : undefined,
    q: p.get('q') || undefined,
    grado: p.get('grado') || undefined,
    max_km: n('max_km'),
    max_dias: n('max_dias'),
    fiables: p.get('fiables') === 'true' ? true : undefined,
    con_ventas: p.get('con_ventas') === 'true' ? true : undefined,
    // 13/11 (Pau): por defecto solo vendedores con valoraciones; «false» explícito para ver todos
    con_valoraciones: p.get('con_valoraciones') === 'false' ? undefined : true,
    min_valoraciones: n('min_valoraciones'),
  };
}

export function Oportunidades() {
  const [params, setParams] = useSearchParams();
  const filtros = useMemo(() => leerFiltros(params), [params]);
  const [items, setItems] = useState<Oportunidad[]>([]);
  const [total, setTotal] = useState(0);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<unknown>();
  const [abiertos, setAbiertos] = useState(false);
  const [nichos, setNichos] = useState<string[]>(['consolas', 'moviles', 'lego']);
  const ahora = useAhora();

  useEffect(() => {
    api.ajustes().then((a) => Array.isArray(a.nichos) && setNichos(a.nichos as string[])).catch(() => {});
  }, []);

  async function cargar(desde: number) {
    setCargando(true);
    try {
      const r = await api.oportunidades({ ...filtros, limit: POR_PAGINA, offset: desde });
      setTotal(r.total);
      setItems((xs) => (desde === 0 ? r.items : [...xs, ...r.items]));
      setError(undefined);
    } catch (e) {
      setError(e);
    } finally {
      setCargando(false);
    }
  }
  useEffect(() => {
    void cargar(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtros]);

  function poner(cambios: Record<string, string | undefined>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(cambios)) {
      if (v === undefined || v === '') p.delete(k);
      else p.set(k, v);
    }
    setParams(p, { replace: true });
  }

  const activos: [string, string][] = [];
  if (filtros.via) activos.push(['via', filtros.via === 'A' ? 'Vía A tal cual' : 'Vía B con arreglo']);
  if (filtros.min_beneficio !== undefined) activos.push(['min_beneficio', `≥ ${euros(filtros.min_beneficio)} de beneficio`]);
  if (filtros.min_rentabilidad !== undefined) activos.push(['min_rentabilidad', `≥ ${pct(filtros.min_rentabilidad)} rentable`]);
  if (filtros.max_precio !== undefined) activos.push(['max_precio', `Hasta ${euros(filtros.max_precio)}`]);
  if (filtros.riesgo) activos.push(['riesgo', `Riesgo ${filtros.riesgo.replace(/,/g, ' o ')}`]);
  if (filtros.envio) activos.push(['envio', 'Con envío']);
  if (filtros.mano) activos.push(['mano', 'En mano']);
  if (filtros.q) activos.push(['q', `«${filtros.q}»`]);
  if (filtros.grado) activos.push(['grado', `Grado ${filtros.grado.replace(/,/g, ' o ')}`]);
  if (filtros.max_km !== undefined) activos.push(['max_km', `Hasta ${filtros.max_km} km`]);
  if (filtros.max_dias !== undefined) activos.push(['max_dias', `Se vende en ≤ ${filtros.max_dias} días`]);
  if (filtros.fiables) activos.push(['fiables', 'Solo fiables']);
  if (filtros.con_ventas) activos.push(['con_ventas', 'Con ventas reales']);
  if (filtros.con_valoraciones) activos.push(['con_valoraciones', 'Vendedor con valoraciones']);
  if (filtros.min_valoraciones !== undefined) activos.push(['min_valoraciones', `≥ ${filtros.min_valoraciones} valoraciones`]);

  return (
    <div className="pagina">
      <Cabecera titulo="Chollos" sub={cargando && items.length === 0 ? 'Buscando…' : `${total} oportunidades sin decidir`} />

      <div className="filtros-barra">
        <select aria-label="Orden" value={filtros.orden} onChange={(e) => poner({ orden: e.target.value === 'beneficio' ? undefined : e.target.value })}>
          {ORDENES.map(([v, t]) => (
            <option key={v} value={v}>{t}</option>
          ))}
        </select>
        <select aria-label="Nicho" value={filtros.nicho ?? ''} onChange={(e) => poner({ nicho: e.target.value || undefined })}>
          <option value="">Todos los nichos</option>
          {nichos.map((n) => (
            <option key={n} value={n}>{nombreNicho(n)}</option>
          ))}
        </select>
        {!filtros.con_valoraciones && (
          <button className="boton peq" style={{ borderRadius: 999 }} onClick={() => poner({ con_valoraciones: 'true' })}>
            Vendedor con valoraciones
          </button>
        )}
        <button className="boton peq" style={{ borderRadius: 999 }} onClick={() => setAbiertos(true)}>
          <IcFiltro tam={18} /> Filtros{activos.length ? ` (${activos.length})` : ''}
        </button>
        {activos.map(([k, t]) => (
          <button key={k} className="filtro-activo" onClick={() => poner({ [k]: k === 'con_valoraciones' ? 'false' : undefined })} aria-label={`Quitar filtro: ${t}`}>
            {t} <span aria-hidden="true">✕</span>
          </button>
        ))}
      </div>

      {error ? <CajaError error={error} reintentar={() => cargar(0)} /> : null}
      {cargando && items.length === 0 && !error && <Cargando alto={116} filas={4} />}
      {!cargando && !error && items.length === 0 && (
        <Vacio titulo="Nada con estos filtros">
          <span>Prueba a bajar el beneficio mínimo o a quitar algún filtro.</span>
          {activos.length > 0 && (
            <button className="boton" onClick={() => setParams(filtros.orden !== 'beneficio' ? { orden: filtros.orden! } : {}, { replace: true })}>
              Quitar filtros
            </button>
          )}
        </Vacio>
      )}

      <div className="lista-ops">
        {items.map((o) => (
          <TarjetaOportunidad key={o.anuncio_id} o={o} ahora={ahora} quitar={() => { setItems((xs) => xs.filter((x) => x.anuncio_id !== o.anuncio_id)); setTotal((t) => t - 1); }} />
        ))}
      </div>

      {items.length < total && (
        <div style={{ textAlign: 'center', marginTop: 16 }}>
          <button className="boton" disabled={cargando} onClick={() => cargar(items.length)}>
            {cargando ? 'Cargando…' : `Cargar más (${total - items.length})`}
          </button>
        </div>
      )}

      <Hoja titulo="Filtros" abierta={abiertos} cerrar={() => setAbiertos(false)}>
        <FormFiltros filtros={filtros} aplicar={(c) => { poner(c); setAbiertos(false); }} />
      </Hoja>
    </div>
  );
}

function TarjetaOportunidad({ o, ahora, quitar }: { o: Oportunidad; ahora: number; quitar: () => void }) {
  const conArreglo = o.via === 'B';
  const [hoja, setHoja] = useState<'ofertar' | 'comprar' | null>(null);
  const { ofertas, acordado } = useOfertas(o.anuncio_id, o.ofertas, hoja !== null);
  const navegar = useNavigate();
  const tostada = useTostada();
  const sugerida = num(ofertas?.sugerida) ?? num(o.apertura);
  return (
    <div className="op-envoltura">
    <Link to={`/oportunidades/${encodeURIComponent(o.anuncio_id)}`} className={`op${o.estado === 'nueva' ? ' nueva' : ''}`}>
      <Foto src={o.foto} nicho={o.nicho} alt={o.titulo} />
      <div className="op-cuerpo">
        <div className="op-cabeza">
          <div className="op-titulo">{o.titulo}</div>
          <Nota nota={o.nota} />
        </div>
        <div className="fila mini secundario" style={{ gap: 6 }}>
          <SelloGrado grado={o.grado} />
          <span>{o.ficha_nombre ?? nombreNicho(o.nicho)}</span>
        </div>
        <div className="op-precios">
          <span className="de-a">
            te cuesta <b>{euros((o as any).desglose?.ofertando?.coste_total ?? o.precio_compra)}</b> → vendes a {euros(o.precio_venta)}
          </span>
          <Etiqueta beneficio={o.beneficio} />
        </div>
        <div className="tenue mini">
          {(() => {
            const of = (o as any).desglose?.ofertando ?? {};
            const peor = (o as any).desglose?.peor_caso ?? {};
            return `Ofertando ${euros(of.compra ?? o.apertura)} (pide ${euros(o.precio_compra)})` +
              (of.envio_compra ? ` + envío ${euros(of.envio_compra)}` : ' · en mano') +
              (of.proteccion ? ` + protección ${euros(of.proteccion)}` : '') +
              (peor.beneficio != null && of.compra != null && of.compra < Number(o.precio_compra) ? ` · si pagas lo que pide: ${euros(peor.beneficio)}` : '');
          })()}
        </div>
        <div className="op-datos">
          <span>{pct(o.rentabilidad)} rentable</span>
          <span>{(o as any).desglose?.tiempo_venta?.limite_inferior ? "más de " : "~"}{dias(o.dias_venta)}{(o as any).desglose?.dias_provisional ? " (provisional)" : ""}</span>
          {conArreglo && <span>B: con arreglo</span>}
          <span>
            {o.ciudad ?? '—'}
            {num(o.distancia_km) !== null ? ` (${n1(o.distancia_km)} km)` : ''}
            {o.envio ? ', envío' : ''}
          </span>
          <span className="tenue">{haceCuanto(o.publicado_en, ahora)}</span>
        </div>
        <div className={`mini${vendedorDudoso(o.vendedor) ? '' : ' secundario'}`} style={vendedorDudoso(o.vendedor) ? { color: 'var(--pierde)', fontWeight: 600 } : undefined}>
          {textoVendedor(o.vendedor)}
        </div>
        <Banderas banderas={(o.banderas ?? []).filter((b) => b !== 'vendedor_sin_valoraciones' && b !== 'vendedor_sin_datos')} />
      </div>
    </Link>
    <div className="op-botones">
      <button className="boton ofertar grande" onClick={() => setHoja('ofertar')}>Ofertar {euros(sugerida)}</button>
      <button className="boton grande" onClick={() => setHoja('comprar')}>Comprar</button>
    </div>
    <div className="fila" style={{ padding: '0 14px 4px', gap: 6 }}>
      <BotonCorregir anuncioId={o.anuncio_id} titulo={o.titulo} fichaId={o.ficha_id} fichaNombre={o.ficha_nombre} grado={o.grado} esOportunidad />
    </div>
    <BotonListaBase fichaId={o.ficha_id} grado={o.grado} />
    <HojaOfertar
      anuncioId={o.anuncio_id}
      ofertas={ofertas}
      abierta={hoja === 'ofertar'}
      cerrar={() => setHoja(null)}
      alHecho={(r) => {
        setHoja(null);
        tostada('Oferta preparada: revisa el mensaje antes de aprobarlo.');
        if (r.negociacion_id) navegar(`/negociaciones/${r.negociacion_id}`);
        else quitar();
      }}
    />
    <HojaComprar
      anuncioId={o.anuncio_id}
      precioDefecto={acordado ?? num(o.precio_compra)}
      acordado={acordado !== null}
      maximo={num(ofertas?.maximo) ?? num(o.maximo)}
      confBaja={o.banderas?.includes('confianza_baja')}
      abierta={hoja === 'comprar'}
      cerrar={() => setHoja(null)}
      alHecho={() => {
        setHoja(null);
        tostada('Comprado: en el stock como «en camino» y con su envío creado.');
        quitar();
      }}
    />
    </div>
  );
}

function FormFiltros({ filtros, aplicar }: { filtros: FiltrosOportunidades; aplicar: (c: Record<string, string | undefined>) => void }) {
  const [via, setVia] = useState(filtros.via ?? '');
  const [minB, setMinB] = useState(filtros.min_beneficio?.toString() ?? '');
  const [minR, setMinR] = useState(filtros.min_rentabilidad !== undefined ? String(Math.round(filtros.min_rentabilidad * 100)) : '');
  const [maxP, setMaxP] = useState(filtros.max_precio?.toString() ?? '');
  const [riesgo, setRiesgo] = useState<string[]>(filtros.riesgo ? filtros.riesgo.split(',') : []);
  const [envio, setEnvio] = useState(!!filtros.envio);
  const [mano, setMano] = useState(!!filtros.mano);
  const [q, setQ] = useState(filtros.q ?? '');
  const [grado, setGrado] = useState<string[]>(filtros.grado ? filtros.grado.split(',') : []);
  const [maxKm, setMaxKm] = useState(filtros.max_km?.toString() ?? '');
  const [maxDias, setMaxDias] = useState(filtros.max_dias?.toString() ?? '');
  const [fiables, setFiables] = useState(!!filtros.fiables);
  const [conVentas, setConVentas] = useState(!!filtros.con_ventas);
  const [conValoraciones, setConValoraciones] = useState(!!filtros.con_valoraciones);
  const [minVal, setMinVal] = useState(filtros.min_valoraciones?.toString() ?? '');
  const [aviso, setAviso] = useState('');

  function enviar() {
    const malos = [minB, minR, maxP, maxKm, maxDias, minVal].some((v) => v !== '' && !Number.isFinite(Number(v.replace(',', '.'))));
    if (malos) {
      setAviso('Revisa las cifras: solo números.');
      return;
    }
    const n = (v: string) => (v === '' ? undefined : String(Number(v.replace(',', '.'))));
    aplicar({
      via: via || undefined,
      min_beneficio: n(minB),
      min_rentabilidad: minR === '' ? undefined : String(Number(minR.replace(',', '.')) / 100),
      max_precio: n(maxP),
      riesgo: riesgo.length && riesgo.length < 3 ? riesgo.join(',') : undefined,
      envio: envio ? 'true' : undefined,
      mano: mano ? 'true' : undefined,
      q: q.trim() || undefined,
      grado: grado.length ? grado.join(',') : undefined,
      max_km: n(maxKm),
      max_dias: n(maxDias),
      fiables: fiables ? 'true' : undefined,
      con_ventas: conVentas ? 'true' : undefined,
      con_valoraciones: conValoraciones ? undefined : 'false',
      min_valoraciones: minVal === '' ? undefined : String(Math.max(0, Math.round(Number(minVal.replace(',', '.'))))),
    });
  }

  return (
    <form className="pila" style={{ gap: 16 }} onSubmit={(e) => { e.preventDefault(); enviar(); }}>
      <label className="campo">
        <span>Buscar</span>
        <input className="entrada" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ps5, iphone 13…" />
      </label>
      <div className="campo">
        <span>Estado del producto</span>
        <div className="fila" style={{ gap: 16 }}>
          {['A', 'B', 'C', 'D'].map((g) => (
            <label key={g} className="casilla">
              <input type="checkbox" checked={grado.includes(g)} onChange={(e) => setGrado((xs) => (e.target.checked ? [...xs, g] : xs.filter((x) => x !== g)))} />
              Grado {g}
            </label>
          ))}
        </div>
      </div>
      <div className="campo">
        <span>Vía</span>
        <div className="segmentos" role="group" aria-label="Vía">
          {[['', 'Todas'], ['A', 'A: tal cual'], ['B', 'B: con arreglo']].map(([v, t]) => (
            <button type="button" key={v} aria-pressed={via === v} onClick={() => setVia(v)}>{t}</button>
          ))}
        </div>
      </div>
      <div className="rejilla tres">
        <label className="campo">
          <span>Beneficio mínimo</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={minB} onChange={(e) => setMinB(e.target.value)} placeholder="30" /><em>€</em></div>
        </label>
        <label className="campo">
          <span>Rentabilidad mínima</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={minR} onChange={(e) => setMinR(e.target.value)} placeholder="20" /><em>%</em></div>
        </label>
        <label className="campo">
          <span>Precio máximo</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={maxP} onChange={(e) => setMaxP(e.target.value)} placeholder="400" /><em>€</em></div>
        </label>
        <label className="campo">
          <span>Distancia máxima</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={maxKm} onChange={(e) => setMaxKm(e.target.value)} placeholder="50" /><em>km</em></div>
        </label>
        <label className="campo">
          <span>Se vende en máximo</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={maxDias} onChange={(e) => setMaxDias(e.target.value)} placeholder="14" /><em>días</em></div>
        </label>
        <label className="campo">
          <span>Valoraciones mín.</span>
          <div className="entrada-con-unidad"><input className="entrada" inputMode="numeric" value={minVal} onChange={(e) => setMinVal(e.target.value)} placeholder="5" /><em>del vendedor</em></div>
        </label>
      </div>
      <div className="campo">
        <span>Riesgo</span>
        <div className="fila" style={{ gap: 16 }}>
          {['bajo', 'medio', 'alto'].map((r) => (
            <label key={r} className="casilla">
              <input type="checkbox" checked={riesgo.includes(r)} onChange={(e) => setRiesgo((xs) => (e.target.checked ? [...xs, r] : xs.filter((x) => x !== r)))} />
              {r[0].toUpperCase() + r.slice(1)}
            </label>
          ))}
        </div>
      </div>
      <label className="casilla">
        <input type="checkbox" checked={fiables} onChange={(e) => setFiables(e.target.checked)} />
        <span>Solo fiables (sin confianza baja, precio sospechoso ni vendedor sin valoraciones)</span>
      </label>
      <label className="casilla">
        <input type="checkbox" checked={conVentas} onChange={(e) => setConVentas(e.target.checked)} />
        <span>Solo productos con ventas reales detectadas</span>
      </label>
      <label className="casilla">
        <input type="checkbox" checked={conValoraciones} onChange={(e) => setConValoraciones(e.target.checked)} />
        <span>Vendedor con valoraciones</span>
      </label>
      <label className="casilla">
        <input type="checkbox" checked={envio} onChange={(e) => setEnvio(e.target.checked)} />
        <span>Solo con envío</span>
      </label>
      <label className="casilla">
        <input type="checkbox" checked={mano} onChange={(e) => setMano(e.target.checked)} />
        <span>Solo en mano (dentro de tu radio)</span>
      </label>
      {aviso && <div className="aviso-error">{aviso}</div>}
      <div className="fila">
        <button className="boton primario" type="submit">Aplicar filtros</button>
        <button className="boton plano" type="button" onClick={() => aplicar({ via: undefined, min_beneficio: undefined, min_rentabilidad: undefined, max_precio: undefined, riesgo: undefined, envio: undefined, mano: undefined, q: undefined, grado: undefined, max_km: undefined, max_dias: undefined, fiables: undefined, con_ventas: undefined, con_valoraciones: undefined, min_valoraciones: undefined })}>
          Quitar todos
        </button>
      </div>
    </form>
  );
}

