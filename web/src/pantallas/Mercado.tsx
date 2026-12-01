import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Estimacion, Grado, Tarea } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, useTostada } from '../componentes/Comunes';
import { IcBuscar, IcFoto } from '../componentes/Iconos';
import { ChipConfianza, Etiqueta, SelloGrado } from '../componentes/Piezas';
import { ProgresoTarea, useTarea } from '../componentes/Tarea';
import { dias, euros, GRADOS, nombreNicho, num, pct } from '../util/formato';
import { imagenABase64, useDatos } from '../util/useDatos';
import { BloqueMercado } from './DetalleOportunidad';

function MediasPrecios() {
  const [grado, setGrado] = useState('');
  const medias = useDatos(() => api.medias(grado || undefined), [grado], 60_000);
  const items = medias.datos?.items ?? [];
  return (
    <section className="tarjeta" style={{ marginBottom: 14 }} aria-label="Media de precios">
      <div className="fila separa">
        <strong>Media de precios</strong>
        <div className="segmentos" role="group" aria-label="Estado">
          {['', ...Object.keys(GRADOS).filter((g) => g !== '*')].map((g) => (
            <button key={g} aria-pressed={grado === g} onClick={() => setGrado(g)}>{g || 'Todos'}</button>
          ))}
        </div>
      </div>
      {medias.error && <p className="tenue pequeno">No se pudo cargar la media de precios.</p>}
      {!medias.datos && !medias.error && <p className="tenue pequeno">Calculando…</p>}
      {medias.datos && items.length === 0 && <p className="tenue pequeno">Aún no hay precios calculados.</p>}
      {items.map((i) => (
        <div key={i.nicho} className="fila separa" style={{ padding: '8px 0', borderTop: '1px solid var(--borde, #2a332e)' }}>
          <div>
            <div>{nombreNicho(i.nicho)}</div>
            <div className="tenue mini">{num(i.fichas)} productos · {num(i.activos)} anuncios · de {euros(i.minimo)} a {euros(i.maximo)}</div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div><strong>{euros(i.media)}</strong> <span className="tenue mini">media</span></div>
            <div className="tenue mini">
              mediana {euros(i.mediana)}
              {i.variacion_7d != null && ` · ${i.variacion_7d > 0 ? '▲' : i.variacion_7d < 0 ? '▼' : '='} ${Math.abs(i.variacion_7d)}% en 7 días`}
            </div>
          </div>
        </div>
      ))}
      {medias.datos && <p className="tenue mini" style={{ marginTop: 6 }}>Se actualiza sola cada minuto · {new Date(medias.datos.calculado).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })}</p>}
    </section>
  );
}

export function Mercado() {
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const nicho = params.get('nicho') ?? '';
  const [texto, setTexto] = useState(q);
  const [tasar, setTasar] = useState(false);
  const [nichos, setNichos] = useState<string[]>(['consolas', 'moviles', 'lego']);
  const tostada = useTostada();

  useEffect(() => {
    api.ajustes().then((a) => Array.isArray(a.nichos) && setNichos(a.nichos as string[])).catch(() => {});
  }, []);

  // Busca al escribir, con una pequeña pausa.
  useEffect(() => {
    const t = setTimeout(() => {
      if (texto !== q) {
        const p = new URLSearchParams(params);
        if (texto) p.set('q', texto);
        else p.delete('q');
        setParams(p, { replace: true });
      }
    }, 280);
    return () => clearTimeout(t);
  }, [texto, q, params, setParams]);

  const fichas = useDatos(() => api.fichas(q, nicho || undefined, 40), [q, nicho]);
  const limites = useDatos(() => api.limites(), []);
  const actualizar = useTarea((t: Tarea) => {
    void limites.recargar();
    if (t.estado === 'hecha') {
      tostada('Mercado actualizado');
      void fichas.recargar();
    }
  });

  return (
    <div className="pagina">
      <Cabecera titulo="Mercado" sub="Precio real por producto y estado, según lo que se vende de verdad">
        <button className="boton" onClick={() => setTasar(true)}>Tasar</button>
      </Cabecera>

      <MediasPrecios />

      <div className="buscador">
        <IcBuscar tam={20} />
        <input className="entrada" type="search" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Busca: ps5, iphone 13, 75192…" aria-label="Buscar fichas" />
      </div>

      <div className="fila separa" style={{ margin: '12px 0' }}>
        <div className="segmentos" role="group" aria-label="Nicho">
          {['', ...nichos].map((n) => (
            <button key={n} aria-pressed={nicho === n} onClick={() => setParams(n ? { ...(q ? { q } : {}), nicho: n } : q ? { q } : {}, { replace: true })}>
              {n ? nombreNicho(n) : 'Todo'}
            </button>
          ))}
        </div>
        {nicho && (
          <button className="boton peq" disabled={actualizar.activa || (actualizar.espera ?? 0) > 0} onClick={() => actualizar.lanzar(() => api.actualizar('nicho', nicho))}>
            Actualizar mercado de {nombreNicho(nicho).toLowerCase()}
          </button>
        )}
      </div>
      {!nicho && <p className="tenue pequeno" style={{ marginBottom: 10 }}>Elige un nicho para poder actualizar su mercado.</p>}

      <div style={{ marginBottom: 12 }}>
        <ProgresoTarea e={actualizar} />
      </div>
      {limites.datos && (
        <p className="tenue mini" style={{ marginBottom: 10 }}>
          Botones usados esta hora: {num(limites.datos.botones.usados_hora) ?? 0} de {num(limites.datos.botones.limite_hora) ?? '—'}
          {limites.datos.wallapop.pausado_hasta && Date.parse(limites.datos.wallapop.pausado_hasta) > Date.now() && (
            <span className="pierde">. Wallapop en pausa hasta {new Date(limites.datos.wallapop.pausado_hasta).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Madrid' })}</span>
          )}
        </p>
      )}

      {fichas.error && <CajaError error={fichas.error} reintentar={fichas.recargar} />}
      {!fichas.datos && !fichas.error && <Cargando alto={64} filas={5} />}
      {fichas.datos && fichas.datos.items.length === 0 && (
        <Vacio titulo={q ? `Nada para «${q}»` : 'Aún no hay fichas'}>
          <span>Prueba con otra palabra, o tasa el producto para que se cree su ficha.</span>
        </Vacio>
      )}
      {fichas.datos && fichas.datos.items.length > 0 && (
        <div className="fichas">
          {fichas.datos.items.map((f) => {
            const principal = f.grados.B ?? f.grados.A ?? Object.values(f.grados)[0];
            return (
              <Link key={f.id} to={`/mercado/${f.id}`} className="ficha-fila">
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600 }}>{f.nombre}</div>
                  <div className="mini tenue">{nombreNicho(f.nicho)}{principal ? `, ${principal.fuente_ventas === 'estimadas' ? '≈ ' : ''}${num(principal.ventas_mes)?.toLocaleString('es-ES', { maximumFractionDigits: 1 }) ?? '—'} ventas/mes en B${principal.fuente_ventas === 'estimadas' ? ' (aprox.)' : ''}` : ''}</div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div className="cifra" style={{ fontSize: '1.2rem', fontWeight: 650 }}>{euros(principal?.precio)}</div>
                  {principal && <div className="mini tenue">se vende en {dias(principal.dias_mediana)}</div>}
                </div>
                <div className="precios-grado">
                  {(['A', 'B', 'C', 'D'] as Grado[]).map((g) =>
                    f.grados[g] ? (
                      <span key={g} title={GRADOS[g]}>
                        <SelloGrado grado={g} /> <span className="cifra">{euros(f.grados[g]!.precio)}</span>
                        {f.grados[g]!.confianza === 'baja' && <span className="tenue">(pocos)</span>}
                      </span>
                    ) : null,
                  )}
                </div>
              </Link>
            );
          })}
        </div>
      )}

      <Hoja titulo="Tasar un producto" abierta={tasar} cerrar={() => setTasar(false)}>
        <Tasar />
      </Hoja>
    </div>
  );
}

function Tasar() {
  const [texto, setTexto] = useState('');
  const [foto, setFoto] = useState<{ base64: string; vista: string } | null>(null);
  const [errorFoto, setErrorFoto] = useState('');
  const tarea = useTarea();
  const resultado = tarea.tarea?.estado === 'hecha' ? tarea.tarea.resultado : null;

  async function elegirFoto(f: File | undefined) {
    setErrorFoto('');
    if (!f) return;
    try {
      setFoto(await imagenABase64(f));
    } catch (e) {
      setErrorFoto((e as Error).message);
    }
  }

  return (
    <div className="pila" style={{ gap: 14 }}>
      <form className="pila" style={{ gap: 12 }} onSubmit={(e) => { e.preventDefault(); if (texto.trim() || foto) tarea.lanzar(() => api.tasar(texto.trim(), foto?.base64)); }}>
        <label className="campo">
          <span>Qué es</span>
          <textarea className="entrada" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="ps5 digital con 2 mandos, caja, va perfecta" rows={2} />
          <small>Pega el título y la descripción de un anuncio, o descríbelo tú. También puedes poner una foto.</small>
        </label>
        <div className="fila">
          <label className="boton">
            <IcFoto tam={18} /> {foto ? 'Cambiar foto' : 'Añadir foto'}
            <input type="file" accept="image/*" capture="environment" hidden onChange={(e) => elegirFoto(e.target.files?.[0])} />
          </label>
          {foto && (
            <div className="adjunto">
              <img src={foto.vista} alt="Foto para tasar" />
              <button type="button" aria-label="Quitar foto" onClick={() => setFoto(null)}>✕</button>
            </div>
          )}
        </div>
        {errorFoto && <div className="aviso-error">{errorFoto}</div>}
        <button className="boton primario" disabled={tarea.activa || (!texto.trim() && !foto) || (tarea.espera ?? 0) > 0}>
          {tarea.activa && <span className="girando" />} Tasar
        </button>
      </form>
      <ProgresoTarea e={tarea} />
      {resultado && <ResultadoTasar r={resultado} />}
    </div>
  );
}

/** El resultado de tasar es identificar() + estimar() + simular(); se lee sin dar por hecho los nombres exactos. */
function ResultadoTasar({ r }: { r: Record<string, unknown> }) {
  const ident = (r.identificar ?? r.identificacion ?? r) as Record<string, unknown>;
  const est = (r.estimar ?? r.mercado ?? r.estimacion ?? null) as Estimacion | null;
  const sim = (r.simular ?? r.simulacion ?? r.desglose ?? null) as Record<string, Record<string, unknown>> | null;
  const precioSug = num((r.precio_sugerido ?? r.precio_compra ?? r.precio) as number);
  const viaSim = sim ? (sim[(sim.elegida as unknown as string) ?? 'A'] ?? sim.A) : null;
  const nombre = (ident.nombre as string) ?? 'Producto sin identificar';
  return (
    <div className="pila" style={{ gap: 12 }}>
      <div className="bloque">
        <div className="fila separa">
          <div>
            <div style={{ fontWeight: 650, fontSize: '1.1rem' }}>{nombre}</div>
            <div className="fila pequeno secundario" style={{ gap: 6, marginTop: 4 }}>
              {typeof ident.grado === 'string' && <SelloGrado grado={ident.grado} />}
              {typeof ident.nicho === 'string' && <span>{nombreNicho(ident.nicho)}</span>}
              {num(ident.conf as number) !== null && <span>seguro al {pct(ident.conf as number)}</span>}
            </div>
          </div>
          {est && <ChipConfianza confianza={est.confianza} />}
        </div>
        {typeof ident.ficha_id === 'number' && (
          <Link to={`/mercado/${ident.ficha_id}`} className="boton peq plano" style={{ paddingLeft: 0, marginTop: 6 }}>Ver ficha</Link>
        )}
      </div>
      {est && <BloqueMercado m={est} compra={precioSug} />}
      {viaSim && precioSug !== null && (
        <div className="bloque fila" style={{ gap: 14 }}>
          <Etiqueta beneficio={viaSim.beneficio as number} />
          <span className="secundario">si lo compras a <b className="cifra">{euros(precioSug)}</b> ({pct(viaSim.rentabilidad as number)} rentable)</span>
        </div>
      )}
    </div>
  );
}
