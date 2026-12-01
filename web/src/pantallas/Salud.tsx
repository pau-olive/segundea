import { api } from '../api/cliente';
import type { Componente } from '../api/tipos';
import { CajaError, Cabecera, Cargando } from '../componentes/Comunes';
import { duracion, fechaHora, haceCuanto, haceSeg, num } from '../util/formato';
import { useAhora, useDatos } from '../util/useDatos';

const NOMBRES: Record<string, [string, string]> = {
  radar: ['Radar', 'Busca anuncios nuevos en Wallapop'],
  seguimiento: ['Seguimiento', 'Vuelve a mirar los anuncios para saber cuáles se venden'],
  motor: ['Motor', 'Normaliza, calcula precios y puntúa oportunidades'],
  tareas: ['Botones', 'Atiende «Actualizar ahora» y «Tasar»'],
  avisos: ['Avisos', 'Manda los avisos al móvil'],
  vigilante: ['Vigilante', 'Comprueba que todo lo demás sigue vivo'],
  api: ['API', 'Lo que usa esta web y la app'],
  negociador: ['Negociador', 'Prepara los mensajes cuando compras'],
  atencion: ['Atención', 'Contesta a los compradores de tus anuncios'],
  canal: ['Canal de Wallapop', 'Lee y envía los mensajes de los chats'],
  externos: ['Externos', 'eBay vendidos y Back Market'],
};

export function Salud() {
  const ahora = useAhora(10_000);
  const d = useDatos(() => api.salud(), [], 30_000);
  const s = d.datos;
  const limites = useDatos(() => api.limites(), [], 30_000);
  const malos = s?.componentes.filter((c) => estadoComp(c) === 'mal').length ?? 0;

  return (
    <div className="pagina estrecha">
      <Cabecera titulo="Salud" sub={s ? `Comprobado ${haceSeg(num(s.actualizado_hace_seg) ?? 0)}` : 'Comprobando…'}>
        <button className="boton peq" onClick={() => { void d.recargar(); void limites.recargar(); }} disabled={d.cargando}>Comprobar</button>
      </Cabecera>
      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!s && !d.error && <Cargando alto={58} filas={6} />}
      {s && (
        <>
          <div className={s.ok ? 'bloque' : 'aviso-error'} style={{ marginBottom: 12 }}>
            {s.ok ? <span className="gana" style={{ fontWeight: 600 }}>Todo funciona.</span> : <span style={{ fontWeight: 600 }}>{malos ? `${malos} ${malos === 1 ? 'pieza falla o va' : 'piezas fallan o van'} con retraso.` : 'Hay algún problema.'}</span>}
          </div>
          <div className="componentes">
            {s.componentes.map((c) => {
              const retraso = num(c.retraso_seg);
              const est = estadoComp(c);
              const [nombre, explica] = NOMBRES[c.componente] ?? [c.componente, ''];
              return (
                <div key={c.componente} className="componente">
                  <span className={`luz ${est === 'mal' ? 'mal' : est === 'ojo' ? 'ojo' : ''}`} aria-label={est === 'bien' ? 'bien' : est === 'ojo' ? 'con avisos' : 'falla'} />
                  <div>
                    <div style={{ fontWeight: 600 }}>{nombre}</div>
                    {explica && <div className="tenue mini">{explica}</div>}
                  </div>
                  <div style={{ textAlign: 'right' }} className="pequeno">
                    <div>latido {haceCuanto(c.ultimo_ok, ahora)}</div>
                    {retraso !== null && est !== 'bien' && <div className="pierde mini">retraso {duracion(retraso)}</div>}
                  </div>
                  {c.error && c.ultimo_error && (est !== 'bien' || (c as { error_vigente?: boolean }).error_vigente) && (
                    <div className="err">
                      Último error {fechaHora(c.ultimo_error)}: {c.error}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
      {limites.datos && (
        <section className="seccion bloque">
          <h3 style={{ marginBottom: 8 }}>Límites</h3>
          <dl className="cuenta">
            <div><dt>Botones usados esta hora</dt><dd>{num(limites.datos.botones.usados_hora) ?? 0} de {num(limites.datos.botones.limite_hora) ?? '—'}</dd></div>
            <div><dt>Peticiones a Wallapop disponibles</dt><dd>{(num(limites.datos.wallapop.tokens) ?? 0).toFixed(1)}</dd></div>
            <div>
              <dt>Wallapop en pausa</dt>
              <dd className={limites.datos.wallapop.pausado_hasta && Date.parse(limites.datos.wallapop.pausado_hasta) > ahora ? 'pierde' : ''}>
                {limites.datos.wallapop.pausado_hasta && Date.parse(limites.datos.wallapop.pausado_hasta) > ahora ? `hasta ${fechaHora(limites.datos.wallapop.pausado_hasta)}` : 'no'}
              </dd>
            </div>
          </dl>
        </section>
      )}
    </div>
  );
}

/** La API dice si cada pieza va bien (`ok`, con su propio umbral); si no lo dice, se estima. */
function estadoComp(c: Componente & { ok?: boolean; error_vigente?: boolean; umbral_seg?: number | null }): 'bien' | 'ojo' | 'mal' {
  if (c.ok === false) return 'mal';
  if (c.ok === true) {
    const r = num(c.retraso_seg);
    const u = num(c.umbral_seg);
    if (r !== null && u !== null && r > u * 0.6) return 'ojo';
    return 'bien';
  }
  return estadoDe(c.ultimo_ok, c.ultimo_error, num(c.retraso_seg));
}

function estadoDe(ok: string | null, error: string | null, retraso: number | null): 'bien' | 'ojo' | 'mal' {
  if (!ok) return 'mal';
  if (error && Date.parse(error) > Date.parse(ok)) return 'mal';
  if (retraso !== null && retraso > 900) return 'mal';
  if (retraso !== null && retraso > 300) return 'ojo';
  if (error && Date.now() - Date.parse(error) < 3_600_000) return 'ojo';
  return 'bien';
}
