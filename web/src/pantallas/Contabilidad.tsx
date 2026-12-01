import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, descargar, guardarFichero, rutaJustificante } from '../api/cliente';
import type { CategoriaGasto, Gasto, LineaLibro, Trimestre } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, textoError, useTostada } from '../componentes/Comunes';
import { IcFoto } from '../componentes/Iconos';
import { euros, eurosSigno, num, ZONA } from '../util/formato';
import { imagenABase64, useDatos } from '../util/useDatos';

export const CATEGORIAS: Record<string, string> = {
  material: 'Material',
  envios: 'Envíos',
  herramientas: 'Herramientas',
  cuota_autonomo: 'Cuota de autónomo',
  gestoria: 'Gestoría',
  ia_software: 'IA y software',
  transporte: 'Transporte',
  otros: 'Otros',
  existencias: 'Compra de género',
  venta: 'Venta',
};
const CATS_GASTO = ['material', 'envios', 'herramientas', 'cuota_autonomo', 'gestoria', 'ia_software', 'transporte', 'otros'] as CategoriaGasto[];
const DAC7_VENTAS = 30;
const DAC7_IMPORTE = 2000;

const fFechaLarga = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, day: 'numeric', month: 'long', year: 'numeric' });
const fFechaCorta = new Intl.DateTimeFormat('es-ES', { timeZone: ZONA, day: 'numeric', month: 'short' });
const fechaDia = (d: string) => fFechaCorta.format(new Date(`${d.slice(0, 10)}T12:00:00Z`));

function hoyMadrid() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: ZONA, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
}
function rangoTrimestre(anio: number, t: number): [string, string] {
  const m1 = (t - 1) * 3 + 1;
  const fin = new Date(Date.UTC(anio, m1 + 2, 0)).getUTCDate();
  return [`${anio}-${String(m1).padStart(2, '0')}-01`, `${anio}-${String(m1 + 2).padStart(2, '0')}-${fin}`];
}
/** Plazo legal si la API no lo manda: 20 abr, 20 jul, 20 oct y 30 ene. */
function plazoDe(anio: number, t: number) {
  return t === 4 ? `${anio + 1}-01-30` : `${anio}-${['04-20', '07-20', '10-20'][t - 1]}`;
}

function AvisoOrientativo() {
  return (
    <div className="aviso-ojo" role="note" style={{ marginBottom: 14 }}>
      Cálculos orientativos (REBU operación a operación, 303 y 130). Antes de presentar nada, lo revisa el gestor.
    </div>
  );
}

export function Contabilidad() {
  const [params, setParams] = useSearchParams();
  const hoy = hoyMadrid();
  const anio = Number(params.get('anio')) || Number(hoy.slice(0, 4));
  const t = Number(params.get('t')) || Math.ceil(Number(hoy.slice(5, 7)) / 3);
  const vista = (params.get('vista') as 'resumen' | 'libro' | 'gastos') || 'resumen';
  const [exportar, setExportar] = useState(false);

  function poner(c: Record<string, string | number | undefined>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(c)) {
      if (v === undefined) p.delete(k);
      else p.set(k, String(v));
    }
    p.delete('desde');
    p.delete('hasta');
    setParams(p, { replace: true });
  }

  return (
    <div className="pagina">
      <Cabecera titulo="Contabilidad" sub="Libro de ingresos y gastos, IVA REBU y pagos trimestrales">
        <button className="boton" onClick={() => setExportar(true)}>Exportar para el gestor</button>
      </Cabecera>
      <AvisoOrientativo />

      <div className="fila separa" style={{ marginBottom: 14 }}>
        <div className="segmentos" role="tablist" aria-label="Apartado">
          {(
            [
              ['resumen', 'Resumen'],
              ['libro', 'Libro'],
              ['gastos', 'Gastos'],
            ] as const
          ).map(([v, txt]) => (
            <button key={v} role="tab" aria-selected={vista === v} aria-pressed={vista === v} onClick={() => poner({ vista: v === 'resumen' ? undefined : v })}>
              {txt}
            </button>
          ))}
        </div>
        <div className="fila" style={{ gap: 6 }}>
          <button className="boton peq" aria-label="Año anterior" onClick={() => poner({ anio: anio - 1 })}>‹</button>
          <b className="cifra" style={{ minWidth: 44, textAlign: 'center' }}>{anio}</b>
          <button className="boton peq" aria-label="Año siguiente" disabled={anio >= Number(hoy.slice(0, 4))} onClick={() => poner({ anio: anio + 1 })}>›</button>
          <div className="segmentos" role="group" aria-label="Trimestre">
            {[1, 2, 3, 4].map((x) => (
              <button key={x} aria-pressed={t === x} onClick={() => poner({ t: x })}>{x}T</button>
            ))}
          </div>
        </div>
      </div>

      {vista === 'resumen' && <Resumen anio={anio} t={t} hoy={hoy} />}
      {vista === 'libro' && <Libro anio={anio} t={t} />}
      {vista === 'gastos' && <Gastos anio={anio} t={t} />}

      <Hoja titulo="Exportar para el gestor" abierta={exportar} cerrar={() => setExportar(false)}>
        <Exportar anio={anio} t={t} />
      </Hoja>
    </div>
  );
}

// ───────── Resumen ─────────
function Resumen({ anio, t, hoy }: { anio: number; t: number; hoy: string }) {
  const tri = useDatos(() => api.trimestre(anio, t), [anio, t]);
  const an = useDatos(() => api.anioContable(anio), [anio]);
  const q = tri.datos;
  const [verOps, setVerOps] = useState(false);

  return (
    <>
      {tri.error && <CajaError error={tri.error} reintentar={tri.recargar} />}
      {!q && !tri.error && <Cargando alto={200} filas={2} />}
      {q && (
        <>
          <Plazo q={q} hoy={hoy} />
          <div className="cifras" style={{ marginTop: 12 }}>
            <div><div className="valor">{euros(q.m303.resultado, true)}</div><div className="rotulo">IVA a pagar (303)</div></div>
            <div><div className="valor">{euros(q.m130.pago, true)}</div><div className="rotulo">pago a cuenta (130)</div></div>
            <div><div className="valor">{euros(q.ingresos)}</div><div className="rotulo">ingresos del trimestre</div></div>
            <div><div className="valor">{num(q.n_ventas) ?? (q.operaciones ?? []).length}</div><div className="rotulo">ventas del trimestre</div></div>
          </div>

          <div className="rejilla dos" style={{ marginTop: 12 }}>
            <section className="bloque">
              <h3 style={{ marginBottom: 8 }}>Modelo 303, {t}.º trimestre</h3>
              <dl className="cuenta">
                <div><dt>Ingresos por ventas</dt><dd>{euros(q.ingresos, true)}</dd></div>
                <div><dt>Compras de género</dt><dd>{euros(q.compras, true)}</dd></div>
                {num(q.consumo_existencias) !== null && <div><dt>Coste de lo vendido <small>compras de lo que se ha vendido</small></dt><dd>{euros(q.consumo_existencias, true)}</dd></div>}
                <div><dt>Otros gastos</dt><dd>{euros(q.gastos, true)}</dd></div>
                <div><dt>Margen REBU <small>ventas con margen positivo</small></dt><dd>{euros(q.margen_rebu, true)}</dd></div>
                <div><dt>IVA REBU devengado <small>21/121 del margen</small></dt><dd>{euros(q.iva_rebu, true)}</dd></div>
                <div><dt>IVA soportado deducible <small>de los gastos</small></dt><dd>−{euros(q.iva_soportado, true)}</dd></div>
                <div className="total"><dt>Resultado 303</dt><dd>{euros(q.m303.resultado, true)}</dd></div>
              </dl>
              {(num(q.m303.resultado) ?? 0) < 0 && <p className="tenue pequeno" style={{ marginTop: 8 }}>Sale a compensar: el gestor decide si se compensa o se pide.</p>}
            </section>
            <section className="bloque">
              <h3 style={{ marginBottom: 8 }}>Modelo 130</h3>
              <dl className="cuenta">
                <div><dt>Rendimiento acumulado del año <small>ingresos − gastos, sin IVA</small></dt><dd>{euros(q.m130.rendimiento_acumulado, true)}</dd></div>
                <div><dt>20 % del rendimiento</dt><dd>{euros(Math.max(0, (num(q.m130.rendimiento_acumulado) ?? 0) * 0.2), true)}</dd></div>
                <div className="total"><dt>Pago de este trimestre <small>menos lo ya pagado</small></dt><dd>{euros(q.m130.pago, true)}</dd></div>
              </dl>
            </section>
          </div>

          {(q.operaciones ?? []).length > 0 && (
            <section className="bloque" style={{ marginTop: 12 }}>
              <button className="boton plano peq" style={{ paddingLeft: 0 }} aria-expanded={verOps} onClick={() => setVerOps((x) => !x)}>
                {verOps ? '▾' : '▸'} Ventas del trimestre, una a una ({q.operaciones.length})
              </button>
              {verOps && <div className="tabla-envoltura" style={{ marginTop: 10 }}>
                <table className="tabla">
                  <thead>
                    <tr><th>Fecha</th><th>Artículo</th><th className="num">Venta</th><th className="num">Compra y costes</th><th className="num">Margen</th><th className="num">IVA</th></tr>
                  </thead>
                  <tbody>
                    {q.operaciones.map((o, i) => (
                      <tr key={i}>
                        <td className="cifra" style={{ whiteSpace: 'nowrap' }}>{o.fecha ? fechaDia(o.fecha) : '—'}</td>
                        <td>{o.concepto ?? o.titulo ?? '—'}</td>
                        <td className="num">{euros(o.precio_venta)}</td>
                        <td className="num">{euros(num(o.coste_total as number | undefined) ?? (num(o.precio_compra) ?? 0) + (num(o.costes) ?? num(o.costes_directos as number | undefined) ?? 0))}</td>
                        <td className={`num ${(num(o.margen) ?? 0) < 0 ? 'pierde' : ''}`}>{eurosSigno(o.margen)}</td>
                        <td className="num">{euros(o.iva, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>}
            </section>
          )}
        </>
      )}

      <section className="seccion">
        <h2>Año {anio}</h2>
        {an.error && <CajaError error={an.error} reintentar={an.recargar} />}
        {!an.datos && !an.error && <Cargando alto={160} />}
        {an.datos && (
          <div className="rejilla dos">
            <div className="bloque">
              <div className="tabla-envoltura">
                <table className="tabla">
                  <thead>
                    <tr><th>Trimestre</th><th className="num">Ingresos</th><th className="num">Compras y gastos</th><th className="num">303</th><th className="num">130</th></tr>
                  </thead>
                  <tbody>
                    {an.datos.trimestres.map((x) => (
                      <tr key={x.t} style={x.t === t ? { fontWeight: 650 } : undefined}>
                        <td>{x.t}.º</td>
                        <td className="num">{euros(x.ingresos)}</td>
                        <td className="num">{euros((num(x.compras) ?? 0) + (num(x.gastos) ?? 0))}</td>
                        <td className="num">{euros(x.m303?.resultado, true)}</td>
                        <td className="num">{euros(x.m130?.pago, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td>Total</td>
                      <td className="num">{euros(an.datos.total.ingresos as number)}</td>
                      <td className="num">{euros((num(an.datos.total.compras as number) ?? 0) + (num(an.datos.total.gastos as number) ?? 0))}</td>
                      <td className="num">{euros((an.datos.total.m303_resultado as number | undefined) ?? (an.datos.total.m303 as Trimestre['m303'] | undefined)?.resultado, true)}</td>
                      <td className="num">{euros((an.datos.total.m130_pagos as number | undefined) ?? (an.datos.total.m130 as Trimestre['m130'] | undefined)?.pago, true)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </div>
            <div className="bloque">
              <h3 style={{ marginBottom: 4 }}>DAC7: lo que las plataformas informan a Hacienda</h3>
              <p className="secundario pequeno" style={{ marginBottom: 12 }}>
                Wallapop, Vinted y compañía tienen que informar de quien pase de {DAC7_VENTAS} ventas o {euros(DAC7_IMPORTE)} al año en su plataforma.
              </p>
              {an.datos.dac7.length === 0 && <p className="tenue pequeno">Sin ventas este año.</p>}
              <div className="pila" style={{ gap: 14 }}>
                {an.datos.dac7.map((d) => (
                  <BarrasDac7 key={d.plataforma} plataforma={d.plataforma} ventas={num(d.ventas) ?? 0} importe={num(d.importe) ?? 0} />
                ))}
              </div>
            </div>
          </div>
        )}
      </section>
    </>
  );
}

function Plazo({ q, hoy }: { q: Trimestre; hoy: string }) {
  // plazo_efectivo: si el día cae en festivo o fin de semana, se pasa al siguiente hábil
  const plazo = (q.plazo_efectivo ?? q.plazo ?? plazoDe(q.anio, q.t)).slice(0, 10);
  const dias = Math.round((Date.parse(`${plazo}T12:00:00Z`) - Date.parse(`${hoy}T12:00:00Z`)) / 86_400_000);
  const clase = dias < 0 ? 'mal' : dias <= 10 ? 'mal' : dias <= 20 ? 'ojo' : '';
  const finTrimestre = rangoTrimestre(q.anio, q.t)[1];
  const abierto = hoy <= finTrimestre;
  return (
    <section className={`plazo ${clase}`}>
      <div>
        <div className="pequeno">Modelos 303 y 130 del {q.t}.º trimestre de {q.anio}</div>
        <div style={{ fontWeight: 650, fontSize: '1.1rem' }}>Presentar hasta el {fFechaLarga.format(new Date(`${plazo}T12:00:00Z`))}</div>
        {abierto && <div className="pequeno">El trimestre aún no ha terminado: las cifras pueden cambiar.</div>}
      </div>
      <div className="cuenta-atras">
        <b className="cifra">{dias < 0 ? Math.abs(dias) : dias}</b>
        <span>{dias < 0 ? 'días de retraso' : dias === 1 ? 'día' : 'días'}</span>
      </div>
    </section>
  );
}

function BarrasDac7({ plataforma, ventas, importe }: { plataforma: string; ventas: number; importe: number }) {
  const pv = Math.min(1, ventas / DAC7_VENTAS);
  const pi = Math.min(1, importe / DAC7_IMPORTE);
  const nivel = (p: number) => (p >= 1 ? 'mal' : p >= 0.8 ? 'ojo' : '');
  const cerca = Math.max(pv, pi) >= 0.8;
  return (
    <div className="pila" style={{ gap: 6 }}>
      <div className="fila separa">
        <b style={{ textTransform: 'capitalize' }}>{plataforma}</b>
        {cerca && <span className={`chip ${Math.max(pv, pi) >= 1 ? 'mala' : 'ojo'}`}>{Math.max(pv, pi) >= 1 ? 'Pasa el umbral: informará de ti' : 'Cerca del umbral'}</span>}
      </div>
      <div className="dac7">
        <span className="pequeno">Ventas</span>
        <div className={`barra-dac7 ${nivel(pv)}`} role="meter" aria-valuemin={0} aria-valuemax={DAC7_VENTAS} aria-valuenow={ventas} aria-label={`Ventas en ${plataforma}`}>
          <i style={{ width: `${pv * 100}%` }} />
        </div>
        <span className="cifra pequeno">{ventas} de {DAC7_VENTAS}</span>
      </div>
      <div className="dac7">
        <span className="pequeno">Importe</span>
        <div className={`barra-dac7 ${nivel(pi)}`} role="meter" aria-valuemin={0} aria-valuemax={DAC7_IMPORTE} aria-valuenow={importe} aria-label={`Importe en ${plataforma}`}>
          <i style={{ width: `${pi * 100}%` }} />
        </div>
        <span className="cifra pequeno">{euros(importe)} de {euros(DAC7_IMPORTE)}</span>
      </div>
    </div>
  );
}

// ───────── Libro ─────────
function Libro({ anio, t }: { anio: number; t: number }) {
  const [params, setParams] = useSearchParams();
  const [d0, h0] = rangoTrimestre(anio, t);
  const desde = params.get('desde') || d0;
  const hasta = params.get('hasta') || h0;
  const tipo = (params.get('tipo') as 'ingreso' | 'gasto' | null) ?? undefined;
  const libro = useDatos(() => api.libro({ desde, hasta, tipo }), [desde, hasta, tipo]);
  const [verJust, setVerJust] = useState<string | null>(null);

  function poner(k: string, v: string | undefined) {
    const p = new URLSearchParams(params);
    if (v) p.set(k, v);
    else p.delete(k);
    setParams(p, { replace: true });
  }
  const tot = libro.datos?.totales ?? {};

  return (
    <>
      <div className="filtros-libro">
        <label className="campo"><span>Desde</span><input type="date" className="entrada" value={desde} max={hasta} onChange={(e) => poner('desde', e.target.value)} /></label>
        <label className="campo"><span>Hasta</span><input type="date" className="entrada" value={hasta} min={desde} onChange={(e) => poner('hasta', e.target.value)} /></label>
        <div className="campo">
          <span>Tipo</span>
          <div className="segmentos" role="group" aria-label="Tipo">
            <button aria-pressed={!tipo} onClick={() => poner('tipo', undefined)}>Todo</button>
            <button aria-pressed={tipo === 'ingreso'} onClick={() => poner('tipo', 'ingreso')}>Ingresos</button>
            <button aria-pressed={tipo === 'gasto'} onClick={() => poner('tipo', 'gasto')}>Gastos</button>
          </div>
        </div>
      </div>

      {libro.datos && (
        <div className="cifras" style={{ margin: '12px 0' }}>
          <div><div className="valor gana">{euros(tot.ingresos, true)}</div><div className="rotulo">ingresos</div></div>
          <div><div className="valor">{euros(tot.gastos, true)}</div><div className="rotulo">gastos</div></div>
          <div><div className="valor">{euros(tot.iva_repercutido ?? tot.iva_rebu, true)}</div><div className="rotulo">IVA de las ventas</div></div>
          <div><div className="valor">{eurosSigno(tot.resultado ?? tot.resultado_caja)}</div><div className="rotulo">resultado sin IVA</div></div>
        </div>
      )}

      {libro.error && <CajaError error={libro.error} reintentar={libro.recargar} />}
      {!libro.datos && !libro.error && <Cargando alto={44} filas={6} />}
      {libro.datos && libro.datos.items.length === 0 && <Vacio titulo="Sin apuntes en estas fechas" />}
      {libro.datos && libro.datos.items.length > 0 && (
        <div className="bloque" style={{ padding: '2px 14px' }}>
          <div className="tabla-envoltura solo-escritorio">
            <table className="tabla">
              <thead>
                <tr><th>Fecha</th><th>Concepto</th><th>Categoría</th><th className="num">Base</th><th className="num">IVA</th><th className="num">Importe</th><th /></tr>
              </thead>
              <tbody>
                {libro.datos.items.map((l, i) => (
                  <tr key={i}>
                    <td className="cifra" style={{ whiteSpace: 'nowrap' }}>{fechaDia(l.fecha)}</td>
                    <td>{l.concepto}</td>
                    <td className="secundario">{CATEGORIAS[l.categoria ?? ''] ?? l.categoria ?? '—'}</td>
                    <td className="num">{euros(l.base, true)}</td>
                    <td className="num">{euros(l.iva, true)}</td>
                    <td className={`num ${l.tipo === 'ingreso' ? 'gana' : ''}`}>{l.tipo === 'ingreso' ? '+' : '−'}{euros(l.importe, true)}</td>
                    <td>{l.justificante && <button className="boton peq plano" onClick={() => setVerJust(l.justificante)}>Ticket</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="solo-movil">
            {libro.datos.items.map((l, i) => <FilaLibro key={i} l={l} ver={setVerJust} />)}
          </div>
        </div>
      )}
      <VisorJustificante ruta={verJust} cerrar={() => setVerJust(null)} />
    </>
  );
}

function FilaLibro({ l, ver }: { l: LineaLibro; ver: (r: string) => void }) {
  return (
    <div className="venta">
      <div className="venta-titulo" style={{ whiteSpace: 'normal' }}>{l.concepto}</div>
      <b className={`cifra venta-precio ${l.tipo === 'ingreso' ? 'gana' : ''}`}>{l.tipo === 'ingreso' ? '+' : '−'}{euros(l.importe, true)}</b>
      <div className="venta-datos">
        <span className="cifra">{fechaDia(l.fecha)}</span>
        <span>{CATEGORIAS[l.categoria ?? ''] ?? l.categoria}</span>
        {(num(l.iva) ?? 0) !== 0 && <span>IVA {euros(l.iva, true)}</span>}
        {l.justificante && <button className="boton peq plano" style={{ minHeight: 0, padding: '0 4px' }} onClick={() => ver(l.justificante!)}>Ver ticket</button>}
      </div>
    </div>
  );
}

// ───────── Gastos ─────────
function Gastos({ anio, t }: { anio: number; t: number }) {
  const tostada = useTostada();
  const [d0, h0] = rangoTrimestre(anio, t);
  const gastos = useDatos(() => api.gastos({ desde: d0, hasta: h0 }), [d0, h0]);
  const [editando, setEditando] = useState<Gasto | 'nuevo' | null>(null);
  const [borrar, setBorrar] = useState<Gasto | null>(null);
  const [verJust, setVerJust] = useState<string | null>(null);
  // Por si la API no filtra por fechas, se filtra también aquí.
  const items = (gastos.datos ?? []).filter((g) => g.fecha >= d0 && g.fecha <= h0);
  const total = items.reduce((s, g) => s + (num(g.importe) ?? 0), 0);
  const iva = items.filter((g) => g.deducible).reduce((s, g) => s + (num(g.iva_soportado) ?? 0), 0);

  async function confirmarBorrar(g: Gasto) {
    try {
      await api.borrarGasto(g.id);
      tostada('Gasto borrado');
      setBorrar(null);
      void gastos.recargar();
    } catch (e) {
      tostada(textoError(e), true);
    }
  }

  return (
    <>
      <div className="fila separa" style={{ marginBottom: 12 }}>
        <span className="secundario">
          {items.length} gastos, <b className="cifra">{euros(total, true)}</b> en total, <b className="cifra">{euros(iva, true)}</b> de IVA deducible
        </span>
        <button className="boton primario" onClick={() => setEditando('nuevo')}>Añadir gasto</button>
      </div>
      {gastos.error && <CajaError error={gastos.error} reintentar={gastos.recargar} />}
      {!gastos.datos && !gastos.error && <Cargando alto={60} filas={4} />}
      {gastos.datos && items.length === 0 && (
        <Vacio titulo="Sin gastos en este trimestre">
          <span>Apunta material, envíos, cuota de autónomo, gestoría… Con la foto del ticket, el gestor lo tiene todo.</span>
        </Vacio>
      )}
      {items.length > 0 && (
        <div className="lista-ops">
          {items.map((g) => (
            <article key={g.id} className="bloque pila" style={{ margin: 0, gap: 6 }}>
              <div className="fila separa" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}>
                <div style={{ minWidth: 0 }}>
                  <b className="op-titulo">{g.concepto}</b>
                  <div className="mini secundario">
                    {fechaDia(g.fecha)}, {CATEGORIAS[g.categoria] ?? g.categoria}
                    {g.proveedor ? `, ${g.proveedor}` : ''}
                  </div>
                </div>
                <b className="cifra" style={{ fontSize: '1.15rem' }}>{euros(g.importe, true)}</b>
              </div>
              <div className="fila mini" style={{ gap: 6 }}>
                {(num(g.iva_soportado) ?? 0) > 0 && <span className="chip">IVA {euros(g.iva_soportado, true)}</span>}
                {!g.deducible && <span className="chip mala">No deducible</span>}
                {g.justificante ? <span className="chip buena">Con justificante</span> : <span className="chip ojo">Sin justificante</span>}
              </div>
              <div className="fila">
                {g.justificante && <button className="boton peq" onClick={() => setVerJust(g.justificante)}>Ver justificante</button>}
                <button className="boton peq" onClick={() => setEditando(g)}>Editar</button>
                <button className="boton peq plano peligro" onClick={() => setBorrar(g)}>Borrar</button>
              </div>
            </article>
          ))}
        </div>
      )}

      <Hoja titulo={editando === 'nuevo' ? 'Añadir gasto' : 'Editar gasto'} abierta={editando !== null} cerrar={() => setEditando(null)}>
        {editando !== null && (
          <FormGasto
            key={editando === 'nuevo' ? 'n' : editando.id}
            g={editando === 'nuevo' ? null : editando}
            hecho={(nuevo) => {
              setEditando(null);
              tostada(nuevo ? 'Gasto apuntado' : 'Gasto guardado');
              void gastos.recargar();
            }}
          />
        )}
      </Hoja>
      <Hoja titulo="Borrar gasto" abierta={!!borrar} cerrar={() => setBorrar(null)}>
        {borrar && (
          <>
            <p className="secundario">Se borra «{borrar.concepto}» ({euros(borrar.importe, true)}) del libro{borrar.justificante ? ' junto con su justificante' : ''}.</p>
            <div className="fila" style={{ marginTop: 16 }}>
              <button className="boton primario" onClick={() => confirmarBorrar(borrar)}>Borrar</button>
              <button className="boton plano" onClick={() => setBorrar(null)}>Cancelar</button>
            </div>
          </>
        )}
      </Hoja>
      <VisorJustificante ruta={verJust} cerrar={() => setVerJust(null)} />
    </>
  );
}

function leerComoBase64(f: File): Promise<string> {
  return new Promise((ok, mal) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',')[1] ?? '');
    r.onerror = () => mal(new Error('No se pudo leer el fichero.'));
    r.readAsDataURL(f);
  });
}

function FormGasto({ g, hecho }: { g: Gasto | null; hecho: (nuevo: boolean) => void }) {
  const tostada = useTostada();
  const [importe, setImporte] = useState(g ? String(num(g.importe) ?? '').replace('.', ',') : '');
  const [concepto, setConcepto] = useState(g?.concepto ?? '');
  const [categoria, setCategoria] = useState<CategoriaGasto>(g?.categoria ?? 'material');
  const [fecha, setFecha] = useState(g?.fecha?.slice(0, 10) ?? hoyMadrid());
  const [iva, setIva] = useState(g ? String(num(g.iva_soportado) ?? 0).replace('.', ',') : '');
  const [deducible, setDeducible] = useState(g?.deducible ?? true);
  const [proveedor, setProveedor] = useState(g?.proveedor ?? '');
  const [notas, setNotas] = useState(g?.notas ?? '');
  const [fichero, setFichero] = useState<{ base64: string; nombre: string; vista?: string } | null>(null);
  const [error, setError] = useState('');
  const [guardando, setGuardando] = useState(false);

  const n = Number(importe.replace(',', '.'));
  const nIva = iva.trim() === '' ? 0 : Number(iva.replace(',', '.'));

  async function elegir(f: File | undefined) {
    if (!f) return;
    try {
      const ext = f.type === 'application/pdf' ? 'pdf' : 'jpg';
      const nombre = `${fecha}-${(concepto || 'gasto').toLowerCase().normalize('NFD').replace(/[^a-z0-9]+/g, '-').slice(0, 40)}.${ext}`;
      if (f.type === 'application/pdf') setFichero({ base64: await leerComoBase64(f), nombre });
      else {
        const r = await imagenABase64(f, 2000);
        setFichero({ base64: r.base64, nombre, vista: r.vista });
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function enviar() {
    if (!(n > 0)) return setError('Pon el importe que pagaste.');
    if (!concepto.trim()) return setError('Pon un concepto.');
    if (!Number.isFinite(nIva) || nIva < 0 || nIva > n) return setError('El IVA tiene que estar entre 0 y el importe.');
    setError('');
    setGuardando(true);
    const datos = {
      fecha,
      concepto: concepto.trim(),
      categoria,
      importe: Math.round(n * 100) / 100,
      iva_soportado: Math.round(nIva * 100) / 100,
      deducible,
      proveedor: proveedor.trim() || null,
      notas: notas.trim() || null,
      ...(fichero ? { justificante_base64: fichero.base64, nombre_fichero: fichero.nombre } : {}),
    };
    try {
      if (g) await api.editarGasto(g.id, datos);
      else await api.crearGasto(datos);
      hecho(!g);
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setGuardando(false);
    }
  }

  return (
    <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
      <label className="campo">
        <span>Importe pagado (con IVA)</span>
        <div className="entrada-con-unidad">
          <input className="entrada cifra" style={{ fontSize: '1.5rem', minHeight: 54 }} inputMode="decimal" value={importe} onChange={(e) => setImporte(e.target.value)} autoFocus={!g} placeholder="0,00" />
          <em>€</em>
        </div>
      </label>
      <label className="campo"><span>Concepto</span><input className="entrada" value={concepto} onChange={(e) => setConcepto(e.target.value)} placeholder="Cajas y papel burbuja" /></label>
      <div className="campo">
        <span>Categoría</span>
        <div className="fila" style={{ gap: 6 }}>
          {CATS_GASTO.map((c) => (
            <button type="button" key={c} className={categoria === c ? 'filtro-activo' : 'chip'} style={{ minHeight: 34, padding: '0 12px', cursor: 'pointer', border: 0 }} aria-pressed={categoria === c} onClick={() => setCategoria(c)}>
              {CATEGORIAS[c]}
            </button>
          ))}
        </div>
      </div>
      <div className="rejilla dos">
        <label className="campo"><span>Fecha</span><input type="date" className="entrada" value={fecha} onChange={(e) => setFecha(e.target.value)} /></label>
        <label className="campo"><span>Proveedor</span><input className="entrada" value={proveedor} onChange={(e) => setProveedor(e.target.value)} placeholder="Amazon, Correos…" /></label>
      </div>
      <div className="campo">
        <span>IVA soportado</span>
        <div className="fila" style={{ flexWrap: 'nowrap' }}>
          <div className="entrada-con-unidad" style={{ flex: 1 }}>
            <input className="entrada cifra" inputMode="decimal" value={iva} onChange={(e) => setIva(e.target.value)} placeholder="0,00" />
            <em>€</em>
          </div>
          <button type="button" className="boton peq" disabled={!(n > 0)} onClick={() => setIva(String(Math.round(((n * 21) / 121) * 100) / 100).replace('.', ','))}>21 % incluido</button>
          <button type="button" className="boton peq plano" onClick={() => setIva('0')}>Sin IVA</button>
        </div>
        <small>Solo si el ticket o la factura lleva IVA desglosado. Lo de particulares (Wallapop) va sin IVA.</small>
      </div>
      <label className="casilla">
        <input type="checkbox" checked={deducible} onChange={(e) => setDeducible(e.target.checked)} />
        <span>Deducible (es para el negocio)</span>
      </label>
      <div className="campo">
        <span>Justificante</span>
        <div className="fila">
          <label className="boton">
            <IcFoto tam={18} /> {fichero || g?.justificante ? 'Cambiar foto del ticket' : 'Foto del ticket'}
            <input type="file" accept="image/*,application/pdf" capture="environment" hidden onChange={(e) => { void elegir(e.target.files?.[0]); e.target.value = ''; }} />
          </label>
          {fichero?.vista && <img src={fichero.vista} alt="Ticket" style={{ width: 52, height: 52, objectFit: 'cover', borderRadius: 6 }} />}
          {fichero && !fichero.vista && <span className="chip">{fichero.nombre}</span>}
          {!fichero && g?.justificante && <span className="chip buena">Ya tiene uno</span>}
        </div>
      </div>
      <label className="campo"><span>Notas</span><textarea className="entrada" rows={2} value={notas} onChange={(e) => setNotas(e.target.value)} /></label>
      {error && <div className="aviso-error">{error}</div>}
      <button className="boton primario grande" disabled={guardando}>{guardando && <span className="girando" />} {g ? 'Guardar' : 'Apuntar gasto'}</button>
    </form>
  );
}

function VisorJustificante({ ruta, cerrar }: { ruta: string | null; cerrar: () => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [tipo, setTipo] = useState('');
  const [nombre, setNombre] = useState('');
  const [blob, setBlob] = useState<Blob | null>(null);
  const [error, setError] = useState<unknown>();
  useEffect(() => {
    if (!ruta) return;
    let vivo = true;
    let creada: string | null = null;
    setUrl(null);
    setError(undefined);
    const limpia = ruta.replace(/^.*justificantes\//, '');
    descargar(rutaJustificante(limpia), limpia.split('/').pop() || 'justificante')
      .then(({ blob, nombre }) => {
        if (!vivo) return;
        creada = URL.createObjectURL(blob);
        setUrl(creada);
        setTipo(blob.type);
        setNombre(nombre);
        setBlob(blob);
      })
      .catch((e) => vivo && setError(e));
    return () => {
      vivo = false;
      if (creada) URL.revokeObjectURL(creada);
    };
  }, [ruta]);
  return (
    <Hoja titulo="Justificante" abierta={!!ruta} cerrar={cerrar}>
      {error ? <CajaError error={error} /> : null}
      {!url && !error && <Cargando alto={240} />}
      {url && (tipo.startsWith('image/') ? (
        <img src={url} alt="Justificante" style={{ width: '100%', maxHeight: '60dvh', objectFit: 'contain', borderRadius: 8, background: 'var(--superficie-2)' }} />
      ) : (
        <p className="secundario">Es un {tipo === 'application/pdf' ? 'PDF' : 'fichero'}: ábrelo o descárgalo.</p>
      ))}
      {url && (
        <div className="fila" style={{ marginTop: 12 }}>
          <a className="boton" href={url} target="_blank" rel="noreferrer">Abrir</a>
          <button className="boton" onClick={() => blob && guardarFichero(blob, nombre)}>Descargar</button>
        </div>
      )}
    </Hoja>
  );
}

// ───────── Exportar ─────────
function Exportar({ anio, t }: { anio: number; t: number }) {
  const tostada = useTostada();
  const [alcance, setAlcance] = useState<'t' | 'anio'>('t');
  const [formato, setFormato] = useState<'xlsx' | 'csv'>('xlsx');
  const [bajando, setBajando] = useState(false);
  const nombre = useMemo(() => `segundea-${anio}${alcance === 't' ? `-${t}T` : ''}.${formato}`, [anio, t, alcance, formato]);

  async function bajar() {
    setBajando(true);
    try {
      const q = new URLSearchParams({ anio: String(anio), formato, ...(alcance === 't' ? { t: String(t) } : {}) });
      const r = await descargar(`/contabilidad/exportar?${q}`, nombre);
      guardarFichero(r.blob, r.nombre);
      tostada(`Descargado ${r.nombre}`);
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setBajando(false);
    }
  }

  return (
    <div className="pila" style={{ gap: 14 }}>
      <p className="secundario">Libro de ingresos y gastos más el resumen trimestral, listo para mandárselo al gestor. Es orientativo: él lo revisa antes de presentar.</p>
      <div className="campo">
        <span>Qué</span>
        <div className="segmentos" role="group">
          <button aria-pressed={alcance === 't'} onClick={() => setAlcance('t')}>{t}.º trimestre de {anio}</button>
          <button aria-pressed={alcance === 'anio'} onClick={() => setAlcance('anio')}>Todo {anio}</button>
        </div>
      </div>
      <div className="campo">
        <span>Formato</span>
        <div className="segmentos" role="group">
          <button aria-pressed={formato === 'xlsx'} onClick={() => setFormato('xlsx')}>Excel</button>
          <button aria-pressed={formato === 'csv'} onClick={() => setFormato('csv')}>CSV</button>
        </div>
      </div>
      <button className="boton primario grande" disabled={bajando} onClick={bajar}>{bajando && <span className="girando" />} Descargar {nombre}</button>
    </div>
  );
}
