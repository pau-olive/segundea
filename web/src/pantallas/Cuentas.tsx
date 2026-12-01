import { useSearchParams } from 'react-router-dom';
import { api } from '../api/cliente';
import { CajaError, Cabecera, Cargando } from '../componentes/Comunes';
import { Etiqueta } from '../componentes/Piezas';
import { euros, eurosSigno, mesActual, mesCorto, nombreMes, nombreNicho, num } from '../util/formato';
import { useDatos } from '../util/useDatos';

function moverMes(ym: string, d: number) {
  const [a, m] = ym.split('-').map(Number);
  const t = new Date(Date.UTC(a, m - 1 + d, 15));
  return t.toISOString().slice(0, 7);
}

export function Cuentas() {
  const [params, setParams] = useSearchParams();
  const mes = params.get('mes') || mesActual();
  const d = useDatos(() => api.cuentas(mes), [mes]);
  const c = d.datos;
  const esActual = mes >= mesActual();

  const maxBarra = Math.max(1, ...(c?.por_mes ?? []).flatMap((m) => [num(m.beneficio) ?? 0, num(m.beneficio_estimado) ?? 0]));
  const acierto = num(c?.acierto_pct);

  return (
    <div className="pagina">
      <Cabecera titulo="Cuentas" sub="Lo vendido de verdad, con el IVA del régimen REBU ya restado">
        <div className="fila" role="group" aria-label="Mes">
          <button className="boton peq" onClick={() => setParams({ mes: moverMes(mes, -1) })} aria-label="Mes anterior">‹</button>
          <span style={{ minWidth: 150, textAlign: 'center', fontWeight: 600 }}>{nombreMes(mes)}</span>
          <button className="boton peq" disabled={esActual} onClick={() => setParams({ mes: moverMes(mes, 1) })} aria-label="Mes siguiente">›</button>
        </div>
      </Cabecera>

      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!c && !d.error && <Cargando alto={160} filas={2} />}
      {c && (
        <>
          <div className="rejilla dos">
            <section className="bloque">
              <div className="secundario pequeno">Beneficio del mes</div>
              <div style={{ margin: '8px 0 12px' }}><Etiqueta beneficio={c.beneficio} grande /></div>
              <dl className="cuenta">
                <div><dt>Ventas ({num(c.vendidos) ?? 0})</dt><dd>{euros(c.ingresos)}</dd></div>
                <div><dt>Compras, envíos y arreglos</dt><dd>−{euros(c.costes)}</dd></div>
                <div><dt>IVA REBU <small>21/121 del margen</small></dt><dd>−{euros(c.iva_rebu, true)}</dd></div>
                <div className="total"><dt>Beneficio</dt><dd className={(num(c.beneficio) ?? 0) >= 0 ? 'gana' : 'pierde'}>{eurosSigno(c.beneficio)}</dd></div>
              </dl>
            </section>
            <section className="bloque">
              <div className="secundario pequeno">Acierto de las estimaciones</div>
              <div className="cifra" style={{ fontSize: '2.4rem', fontWeight: 650, lineHeight: 1.1, margin: '6px 0' }}>{acierto === null ? '—' : `${Math.round(acierto)} %`}</div>
              <p className="secundario pequeno" style={{ maxWidth: '52ch' }}>
                Se esperaba ganar <b className="cifra">{euros(c.beneficio_estimado)}</b> con lo vendido este mes y se han ganado <b className="cifra">{euros(c.beneficio)}</b>.
                {acierto !== null && (acierto < 85 ? ' Las estimaciones van optimistas: conviene subir el margen de imprevistos.' : acierto > 115 ? ' Las estimaciones van prudentes.' : ' Las estimaciones van bien.')}
              </p>
            </section>
          </div>

          {c.por_mes?.length > 0 && (
            <section className="seccion bloque">
              <div className="bloque-titulo">
                <h3>Mes a mes</h3>
                <div className="leyenda">
                  <span><i style={{ background: 'var(--tinta)' }} />real</span>
                  <span><i style={{ border: '1.5px dashed var(--tinta-2)' }} />estimado</span>
                </div>
              </div>
              <div className="barras" role="img" aria-label="Beneficio real y estimado por mes">
                {c.por_mes.map((m) => {
                  const r = Math.max(0, num(m.beneficio) ?? 0);
                  const e = Math.max(0, num(m.beneficio_estimado) ?? 0);
                  return (
                    <button key={m.mes} className="col" style={{ background: 'none', border: 0, padding: 0, cursor: 'pointer', color: 'inherit' }} onClick={() => setParams({ mes: m.mes })} aria-label={`${nombreMes(m.mes)}: ${euros(r)}`}>
                      <div className="par">
                        <i className="real" style={{ height: `${(r / maxBarra) * 100}%` }}>{r > 0 && <em className="valor-barra">{Math.round(r)}</em>}</i>
                        <i className="est" style={{ height: `${(e / maxBarra) * 100}%` }} />
                      </div>
                      <small style={{ fontWeight: m.mes === mes ? 700 : 400, color: m.mes === mes ? 'var(--tinta)' : undefined }}>{mesCorto(m.mes)}</small>
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {c.por_nicho?.length > 0 && (
            <section className="seccion bloque">
              <h3 style={{ marginBottom: 8 }}>Por nicho</h3>
              <div className="tabla-envoltura">
                <table className="tabla">
                  <thead>
                    <tr><th>Nicho</th><th className="num">Vendidos</th><th className="num">Ventas</th><th className="num">Beneficio</th><th className="num">Estimado</th><th className="num">Acierto</th></tr>
                  </thead>
                  <tbody>
                    {c.por_nicho.map((n) => {
                      const b = num(n.beneficio);
                      const e = num(n.beneficio_estimado);
                      const ac = num(n.acierto_pct) ?? (b !== null && e ? (b / e) * 100 : null);
                      return (
                        <tr key={n.nicho}>
                          <td>{nombreNicho(n.nicho)}</td>
                          <td className="num">{num(n.vendidos) ?? '—'}</td>
                          <td className="num">{euros(n.ingresos)}</td>
                          <td className={`num ${(b ?? 0) >= 0 ? 'gana' : 'pierde'}`}>{eurosSigno(b)}</td>
                          <td className="num">{euros(e)}</td>
                          <td className="num">{ac === null ? '—' : `${Math.round(ac)} %`}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
