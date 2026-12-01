import { Link } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Aviso } from '../api/tipos';
import { CajaError, Cargando, useTostada } from '../componentes/Comunes';
import { Foto } from '../componentes/Foto';
import { Etiqueta, Nota, SelloGrado } from '../componentes/Piezas';
import { euros, haceCuanto, nombreMes, mesActual, num, pct, dias } from '../util/formato';
import { useAhora, useDatos } from '../util/useDatos';

const ICONO_AVISO: Record<string, string> = {};

export function Inicio() {
  const ahora = useAhora();
  const tostada = useTostada();
  const resumen = useDatos(() => api.resumen(), [], 60_000);
  const chollos = useDatos(() => api.oportunidades({ orden: 'beneficio', limit: 4 }), [], 120_000);
  const avisos = useDatos(() => api.avisos(), [], 60_000);
  const r = resumen.datos;

  async function leer(a: Aviso) {
    if (a.leido) return;
    try {
      await api.avisoLeido(a.id);
      avisos.poner({ items: (avisos.datos?.items ?? []).map((x) => (x.id === a.id ? { ...x, leido: true } : x)) });
      void resumen.recargar();
    } catch (e) {
      tostada((e as Error).message, true);
    }
  }

  const disponible = num(r?.capital.disponible) ?? 0;
  const enStock = num(r?.capital.en_stock) ?? 0;
  const usado = enStock + disponible > 0 ? enStock / (enStock + disponible) : 0;

  return (
    <div className="pagina">
      <header className="cabecera">
        <div>
          <h1>Hoy</h1>
          <div className="sub">{r ? `Datos de ${haceCuanto(r.ultima_actualizacion, ahora)}` : 'Cargando…'}</div>
        </div>
      </header>

      {resumen.error && !r && <CajaError error={resumen.error} reintentar={resumen.recargar} />}
      {!r && !resumen.error && <Cargando alto={170} />}
      {r && (
        <>
          <section className="bloque" aria-label="Beneficio del mes">
            <div className="fila separa" style={{ alignItems: 'flex-end' }}>
              <div>
                <div className="secundario pequeno">{nombreMes(mesActual())}</div>
                <div className="fila" style={{ marginTop: 6 }}>
                  <Etiqueta beneficio={r.mes.beneficio} grande />
                </div>
                <div className="secundario pequeno" style={{ marginTop: 8 }}>
                  {num(r.mes.vendidos) ?? 0} vendidos, {euros(r.mes.invertido)} invertidos
                </div>
              </div>
              <Link to="/cuentas" className="boton peq plano">Ver cuentas</Link>
            </div>
            <div style={{ marginTop: 16 }}>
              <div className="fila separa pequeno">
                <span>
                  <b className="cifra">{euros(enStock)}</b> <span className="secundario">en stock</span>
                </span>
                <span>
                  <b className="cifra">{euros(disponible)}</b> <span className="secundario">disponible</span>
                </span>
              </div>
              <div className="barra-progreso" style={{ height: 8, borderRadius: 4, marginTop: 8 }} aria-label={`Capital usado ${pct(usado)}`}>
                <i style={{ width: `${Math.min(100, usado * 100)}%`, borderRadius: 4 }} />
              </div>
            </div>
          </section>

          <div className="cifras" style={{ marginTop: 12 }}>
            <Link to="/oportunidades">
              <div className="valor">{num(r.hoy.oportunidades) ?? 0}</div>
              <div className="rotulo">chollos hoy ({num(r.hoy.nuevas) ?? 0} sin ver)</div>
            </Link>
            <Link to="/negociaciones">
              <div className="valor">{num(r.negociaciones_activas) ?? 0}</div>
              <div className="rotulo">tratos abiertos</div>
            </Link>
            <div>
              <div className="valor">{(num(r.hoy.anuncios_nuevos) ?? 0).toLocaleString('es-ES')}</div>
              <div className="rotulo">anuncios nuevos vistos</div>
            </div>
            <a href="#avisos" onClick={(e) => { e.preventDefault(); document.getElementById('avisos')?.scrollIntoView({ behavior: 'smooth' }); }}>
              <div className="valor">{num(r.avisos_sin_leer) ?? 0}</div>
              <div className="rotulo">avisos sin leer</div>
            </a>
          </div>
        </>
      )}

      {r && (r.envios || r.a_la_venta) && (
        <section className="seccion">
          <h2>Ventas y envíos</h2>
          <div className="contadores">
            {r.envios && (
              <>
                <Link to="/envios?sentido=salida" className={`contador${(num(r.envios.por_enviar) ?? 0) > 0 ? ' alerta' : ''}`} style={{ textDecoration: 'none' }}>
                  <b>{num(r.envios.por_enviar) ?? 0}</b>
                  <span>por enviar</span>
                </Link>
                <Link to="/envios?sentido=entrada" className="contador" style={{ textDecoration: 'none' }}>
                  <b>{num(r.envios.en_camino_a_mi) ?? 0}</b>
                  <span>en camino a ti</span>
                </Link>
                <Link to="/envios" className={`contador${(num(r.envios.incidencias) ?? 0) > 0 ? ' alerta' : ''}`} style={{ textDecoration: 'none' }}>
                  <b>{num(r.envios.incidencias) ?? 0}</b>
                  <span>incidencias</span>
                </Link>
                <Link to="/envios?sentido=salida" className="contador" style={{ textDecoration: 'none' }}>
                  <b>{num(r.envios.sin_confirmar) ?? 0}</b>
                  <span>sin confirmar</span>
                </Link>
              </>
            )}
            {r.a_la_venta && (
              <Link to="/venta" className="contador" style={{ textDecoration: 'none', gridColumn: '1 / -1' }}>
                <b>
                  {num(r.a_la_venta.n) ?? 0} <span className="cifra" style={{ fontSize: '1rem', color: 'var(--tinta-2)' }}>a la venta, unos {euros(r.a_la_venta.valor)}</span>
                </b>
              </Link>
            )}
          </div>
        </section>
      )}

      <section className="seccion">
        <div className="fila separa" style={{ marginBottom: 10 }}>
          <h2>Mejores chollos</h2>
          <Link to="/oportunidades" className="boton peq plano">Ver todos</Link>
        </div>
        {chollos.error && <CajaError error={chollos.error} reintentar={chollos.recargar} />}
        {!chollos.datos && !chollos.error && <Cargando alto={64} filas={3} />}
        {chollos.datos && chollos.datos.items.length === 0 && <p className="secundario">No hay chollos ahora mismo. El radar sigue buscando.</p>}
        {chollos.datos && chollos.datos.items.length > 0 && (
          <div className="bloque lista-mini" style={{ padding: '4px 14px' }}>
            {chollos.datos.items.map((o) => (
              <Link key={o.anuncio_id} to={`/oportunidades/${encodeURIComponent(o.anuncio_id)}`} style={{ gridTemplateColumns: '44px 1fr auto auto' }}>
                <Foto src={o.foto} nicho={o.nicho} alt={o.titulo} tam={44} />
                <div style={{ minWidth: 0 }}>
                  <div className="t">{o.ficha_nombre ?? o.titulo}</div>
                  <div className="fila mini secundario" style={{ gap: 6 }}>
                    <SelloGrado grado={o.grado} />
                    <span className="cifra">{euros(o.precio_compra)}</span>
                    <span>se vende en {(o as any).desglose?.tiempo_venta?.limite_inferior ? "más de " : ""}{dias(o.dias_venta)}{(o as any).desglose?.dias_provisional ? " (prov.)" : ""}</span>
                  </div>
                </div>
                <Etiqueta beneficio={o.beneficio} />
                <Nota nota={o.nota} />
              </Link>
            ))}
          </div>
        )}
      </section>

      <section className="seccion" id="avisos">
        <h2>Avisos</h2>
        {avisos.error && <CajaError error={avisos.error} reintentar={avisos.recargar} />}
        {!avisos.datos && !avisos.error && <Cargando alto={48} filas={2} />}
        {avisos.datos && avisos.datos.items.length === 0 && <p className="secundario">Sin avisos.</p>}
        {avisos.datos && avisos.datos.items.length > 0 && (
          <div className="bloque" style={{ padding: '4px 14px' }}>
            {avisos.datos.items.slice(0, 8).map((a) => (
              <div key={a.id} className={`aviso-fila${a.leido ? '' : ' no-leido'}`}>
                <span aria-hidden="true">{ICONO_AVISO[a.tipo] ?? '•'}</span>
                <div>
                  <div className="titulo-aviso">{a.titulo}</div>
                  {a.cuerpo && <div className="secundario pequeno">{a.cuerpo}</div>}
                  <div className="tenue mini">{haceCuanto(a.creado_en, ahora)}</div>
                </div>
                {!a.leido ? (
                  <button className="boton peq plano" onClick={() => leer(a)}>Leído</button>
                ) : (
                  <span />
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
