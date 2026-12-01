import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Grado, PuntoSerie, Tarea } from '../api/tipos';
import { CajaError, Cargando, useTostada } from '../componentes/Comunes';
import { BotonCorregir } from '../componentes/Corregir';
import { Grafica, type SerieGrafica } from '../componentes/Grafica';
import { IcAtras, IcExterno } from '../componentes/Iconos';
import { ChipConfianza } from '../componentes/Piezas';
import { ProgresoTarea, useTarea } from '../componentes/Tarea';
import { dias, euros, fecha, GRADOS, MOTIVOS_VENTA, n1, nombreNicho, num, pct } from '../util/formato';
import { useDatos } from '../util/useDatos';
import { BloqueMercado, FilaAnuncio } from './DetalleOportunidad';

const COLOR: Record<string, string> = { A: '--serie-a', B: '--serie-b', C: '--serie-c', D: '--serie-d', '*': '--tinta-2' };
const fmtEuro = (v: number) => `${Math.round(v)} €`;
const fmtN = (v: number) => String(Math.round(v * 10) / 10);

export function FichaMercado() {
  const { id = '' } = useParams();
  const tostada = useTostada();
  const d = useDatos(() => api.ficha(id), [id]);
  const [grado, setGrado] = useState<Grado | null>(null);
  const gradosDisp = useMemo(() => (['A', 'B', 'C', 'D'] as Grado[]).filter((g) => d.datos?.grados[g]), [d.datos]);
  const g = grado ?? (gradosDisp.includes('B') ? 'B' : gradosDisp[0] ?? 'B');
  const ventas = useDatos(() => api.ventas(id, g), [id, g]);
  const ejemplos = useDatos(() => api.comparables(id, g), [id, g], 60_000);

  const actualizar = useTarea((t: Tarea) => {
    if (t.estado === 'hecha') {
      const r = t.resultado ?? {};
      const partes = [
        num(r.anuncios_nuevos as number) !== null && `${r.anuncios_nuevos} anuncios nuevos`,
        num(r.ventas_nuevas as number) !== null && `${r.ventas_nuevas} ventas nuevas`,
      ].filter(Boolean);
      tostada(partes.length ? `Actualizado: ${partes.join(', ')}` : 'Actualizado');
      void d.recargar();
      void ventas.recargar();
    }
  });

  const grafica = useMemo(() => construirGrafica(d.datos?.serie ?? [], g), [d.datos, g]);

  if (d.error && !d.datos) return <div className="pagina"><VolverMercado /><div style={{ marginTop: 16 }}><CajaError error={d.error} reintentar={d.recargar} /></div></div>;
  if (!d.datos) return <div className="pagina"><VolverMercado /><div style={{ marginTop: 16 }}><Cargando alto={240} filas={2} /></div></div>;

  const { ficha, grados, activos } = d.datos;
  const est = grados[g];
  const activosGrado = activos.filter((a) => !a.grado || a.grado === g);

  return (
    <div className="pagina">
      <VolverMercado />
      <header className="cabecera">
        <div>
          <h1>{ficha.nombre}</h1>
          <div className="sub">{nombreNicho(ficha.nicho)}{ficha.marca ? `, ${ficha.marca}` : ''}</div>
        </div>
        <button className="boton" disabled={actualizar.activa || (actualizar.espera ?? 0) > 0} onClick={() => actualizar.lanzar(() => api.actualizar('ficha', ficha.id))}>
          {actualizar.activa ? <span className="girando" /> : ''} Actualizar ahora
        </button>
      </header>
      <ProgresoTarea e={actualizar} />

      <div className="segmentos" role="group" aria-label="Grado" style={{ margin: '14px 0 12px' }}>
        {gradosDisp.map((x) => (
          <button key={x} aria-pressed={x === g} onClick={() => setGrado(x)}>
            {x}: {GRADOS[x]}
          </button>
        ))}
      </div>

      {est ? (
        <>
          <div className="fila" style={{ marginBottom: 8 }}><ChipConfianza confianza={est.confianza} /><span className="tenue pequeno">con {num(est.n_comparables) ?? 0} ventas comparables</span></div>
          <BloqueMercado m={est} />
          <div className="fila" style={{ marginTop: 8 }}>
            <BotonCorregir soloPrecio fichaId={ficha.id} fichaNombre={ficha.nombre} grado={g} texto={`Corregir el precio del grado ${g}`} alHecho={d.recargar} />
          </div>
        </>
      ) : (
        <p className="secundario">Sin estimación para el grado {g}.</p>
      )}

      <section className="seccion bloque">
        <div className="bloque-titulo">
          <h3>Precio y ventas en el tiempo</h3>
        </div>
        {grafica.x.length > 1 ? (
          <Grafica x={grafica.x} series={grafica.series} formatoIzq={fmtEuro} formatoDer={fmtN} />
        ) : (
          <p className="tenue pequeno">Aún no hay suficientes días de datos para dibujar la evolución.</p>
        )}
        <p className="tenue mini" style={{ marginTop: 6 }}>Líneas: mediana de venta por grado. Barras: ventas al mes del grado {g}.</p>
      </section>

      <section className="seccion">
        <div className="fila separa" style={{ marginBottom: 10 }}>
          <h2>Todos en los que se basa el precio{ejemplos.datos ? ` (${ejemplos.datos.items.length})` : ''}</h2>
          <span className="tenue pequeno">grado {g}</span>
        </div>
        {ejemplos.error && <CajaError error={ejemplos.error} reintentar={ejemplos.recargar} />}
        {!ejemplos.datos && !ejemplos.error && <Cargando alto={44} filas={3} />}
        {ejemplos.datos && ejemplos.datos.items.length === 0 && <p className="tenue">Sin ejemplos guardados para este grado.</p>}
        {ejemplos.datos && ejemplos.datos.items.length > 0 && (
          <>
            <p className="secundario pequeno" style={{ marginBottom: 10 }}>
              {ejemplos.datos.items.length} anuncios · se actualiza solo
              {ejemplos.datos.precio?.fuente ? ` · sale de ${({ ventas: 'ventas detectadas', ventas_ajustadas: 'ventas de otros estados, ajustadas', mixto: 'ventas y anuncios en venta', pedidos: 'anuncios en venta (precio pedido con descuento)' } as Record<string, string>)[ejemplos.datos.precio.fuente] ?? ejemplos.datos.precio.fuente}` : ''}
            </p>
            <div className="bloque" style={{ padding: '2px 14px' }}>
              {ejemplos.datos.items.map((a) => (
                <div key={a.id} className="fila separa" style={{ padding: '8px 0', borderBottom: '1px solid var(--borde, #2a332e)', gap: 10 }}>
                  <div style={{ minWidth: 0 }}>
                    {a.url ? <a href={a.url} target="_blank" rel="noreferrer">{a.titulo ?? a.id} <IcExterno tam={12} /></a> : <span>{a.titulo ?? a.id}</span>}
                    <div className="tenue mini">
                      {a.tipo === 'venta' ? 'Vendido' : a.tipo === 'en venta' ? 'En venta' : a.tipo}
                      {a.grado ? ` · grado ${a.grado}` : ''}{a.ciudad ? ` · ${a.ciudad}` : ''}
                      {a.fecha_venta ? ` · ${fecha(a.fecha_venta)}` : a.publicado_en ? ` · publicado ${fecha(a.publicado_en)}` : ''}
                    </div>
                  </div>
                  <div className="fila" style={{ gap: 6, flexShrink: 0 }}>
                    <strong style={{ whiteSpace: 'nowrap' }}>{euros(a.precio_venta ?? a.precio)}</strong>
                    {(a.tipo === 'venta' || a.tipo === 'en venta') && (
                      <BotonCorregir texto="" anuncioId={a.id} titulo={a.titulo} fichaId={ficha.id} fichaNombre={ficha.nombre} grado={a.grado} esVenta={a.tipo === 'venta'} alHecho={ejemplos.recargar} />
                    )}
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </section>

      <section className="seccion">
        <div className="fila separa" style={{ marginBottom: 10 }}>
          <h2>Ventas detectadas</h2>
          <span className="tenue pequeno">grado {g}</span>
        </div>
        <p className="secundario pequeno" style={{ marginBottom: 10, maxWidth: '68ch' }}>
          Wallapop no dice qué se vende: se deduce de cómo terminan los anuncios. El peso es lo seguros que estamos de que fue una venta, y cuenta así en el precio.
        </p>
        {ventas.error && <CajaError error={ventas.error} reintentar={ventas.recargar} />}
        {!ventas.datos && !ventas.error && <Cargando alto={44} filas={4} />}
        {ventas.datos && ventas.datos.items.length === 0 && <p className="tenue">Ninguna venta detectada en este grado todavía. El radar las cuenta cuando un anuncio se marca vendido o desaparece, así que irán saliendo en los próximos días.</p>}
        {ventas.datos && ventas.datos.items.length > 0 && (
          <div className="bloque" style={{ padding: '2px 14px' }}>
            <div className="tabla-envoltura solo-escritorio">
              <table className="tabla">
                <thead>
                  <tr>
                    <th>Anuncio</th>
                    <th className="num">Precio</th>
                    <th>Peso</th>
                    <th>Por qué</th>
                    <th className="num">Tardó</th>
                    <th className="num">Fecha</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {ventas.datos.items.map((v) => (
                    <tr key={v.anuncio_id}>
                      <td>
                        {v.url ? (
                          <a href={v.url} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                            {v.titulo} <IcExterno tam={13} style={{ verticalAlign: -2, opacity: 0.6 }} />
                          </a>
                        ) : (
                          v.titulo
                        )}
                      </td>
                      <td className="num">{euros(v.precio)}</td>
                      <td style={{ whiteSpace: 'nowrap' }} title={`Peso ${n1(v.peso)}`}>
                        <span className="peso"><i style={{ width: `${Math.round((num(v.peso) ?? 0) * 100)}%` }} /></span>
                        <span className="cifra pequeno">{pct(v.peso)}</span>
                      </td>
                      <td className="pequeno secundario">{MOTIVOS_VENTA[v.motivo] ?? v.motivo}</td>
                      <td className="num">{dias(v.dias)}</td>
                      <td className="num">{fecha(v.fecha)}</td>
                      <td>
                        {!v.propia && <BotonCorregir texto="" anuncioId={v.anuncio_id} titulo={v.titulo} fichaId={ficha.id} fichaNombre={ficha.nombre} grado={v.grado ?? g} esVenta alHecho={ventas.recargar} />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="ventas solo-movil">
              {ventas.datos.items.map((v) => (
                <div key={v.anuncio_id} className="venta">
                  <div className="venta-titulo">
                    {v.url ? (
                      <a href={v.url} target="_blank" rel="noreferrer">
                        {v.titulo} <IcExterno tam={13} style={{ verticalAlign: -2, opacity: 0.6 }} />
                      </a>
                    ) : (
                      v.titulo
                    )}
                  </div>
                  <b className="cifra venta-precio">{euros(v.precio)}</b>
                  <div className="venta-datos">
                    <span title={`Peso ${n1(v.peso)}`}>
                      <span className="peso"><i style={{ width: `${Math.round((num(v.peso) ?? 0) * 100)}%` }} /></span>
                      <span className="cifra">{pct(v.peso)}</span>
                    </span>
                    <span>{MOTIVOS_VENTA[v.motivo] ?? v.motivo}</span>
                    <span>tardó {dias(v.dias)}</span>
                    <span className="tenue">{fecha(v.fecha)}</span>
                    {!v.propia && <BotonCorregir texto="" anuncioId={v.anuncio_id} titulo={v.titulo} fichaId={ficha.id} fichaNombre={ficha.nombre} grado={v.grado ?? g} esVenta alHecho={ventas.recargar} />}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="seccion">
        <div className="fila separa" style={{ marginBottom: 10 }}>
          <h2>Anuncios activos</h2>
          <span className="tenue pequeno">{activosGrado.length} en grado {g}, {activos.length} en total</span>
        </div>
        {activos.length === 0 ? (
          <p className="tenue">No hay anuncios activos de esta ficha.</p>
        ) : (
          <div className="bloque lista-mini" style={{ padding: '4px 14px' }}>
            {activos.slice(0, 40).map((a) => (
              <FilaAnuncio key={a.id} a={a} nicho={ficha.nicho} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function VolverMercado() {
  return (
    <Link className="volver" to="/mercado">
      <IcAtras tam={18} /> Mercado
    </Link>
  );
}

function construirGrafica(serie: PuntoSerie[], g: string): { x: number[]; series: SerieGrafica[] } {
  const fechas = Array.from(new Set(serie.map((p) => p.fecha))).sort();
  const x = fechas.map((f) => Math.floor(Date.parse(`${f.slice(0, 10)}T12:00:00Z`) / 1000));
  const grados = Array.from(new Set(serie.map((p) => p.grado))).filter((x) => x !== '*').sort();
  const indice = new Map(fechas.map((f, i) => [f, i]));
  const series: SerieGrafica[] = grados.map((gr) => {
    const v: (number | null)[] = fechas.map(() => null);
    for (const p of serie) if (p.grado === gr) v[indice.get(p.fecha)!] = num(p.mediana);
    return { nombre: `Grado ${gr}`, color: COLOR[gr] ?? '--tinta-2', valores: v, unidad: ' €' };
  });
  const ventas: (number | null)[] = fechas.map(() => null);
  for (const p of serie) if (p.grado === g) ventas[indice.get(p.fecha)!] = num(p.ventas_mes);
  series.push({ nombre: `Ventas/mes ${g}`, color: '--tenue', valores: ventas, barras: true, eje: 'der' });
  return { x, series };
}
