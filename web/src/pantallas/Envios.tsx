import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Envio, EstadoEnvio, SentidoEnvio } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, textoError, useTostada } from '../componentes/Comunes';
import { Foto } from '../componentes/Foto';
import { duracion, euros, fechaHora, haceCuanto, num } from '../util/formato';
import { useAhora, useDatos } from '../util/useDatos';

export const ESTADOS_ENVIO: Record<EstadoEnvio, string> = {
  pendiente: 'Pendiente',
  preparando: 'Preparando',
  enviado: 'Enviado',
  en_transito: 'En tránsito',
  entregado: 'Entregado',
  confirmado: 'Confirmado',
  incidencia: 'Incidencia',
  devuelto: 'Devuelto',
};
const TRANSPORTISTAS = ['Correos', 'SEUR', 'InPost', 'MRW', 'GLS', 'Correos Express', 'Wallapop Envíos'];

/** El paso natural siguiente, para el botón rápido. */
function siguiente(e: Envio): [EstadoEnvio, string] | null {
  if (e.sentido === 'entrada') {
    if (['pendiente', 'preparando', 'enviado', 'en_transito', 'incidencia'].includes(e.estado)) return ['entregado', 'Ya me ha llegado'];
    return null;
  }
  const pasos: Partial<Record<EstadoEnvio, [EstadoEnvio, string]>> = {
    pendiente: ['enviado', 'Lo he enviado'],
    preparando: ['enviado', 'Lo he enviado'],
    enviado: ['entregado', 'Entregado'],
    en_transito: ['entregado', 'Entregado'],
    entregado: ['confirmado', 'Comprador confirmó'],
  };
  return pasos[e.estado] ?? null;
}

function claseEstado(e: EstadoEnvio) {
  if (e === 'incidencia' || e === 'devuelto') return 'mala';
  if (e === 'confirmado' || e === 'entregado') return 'buena';
  if (e === 'pendiente' || e === 'preparando') return 'ojo';
  return '';
}

/** Primero lo que hay que mandar, por plazo; luego el resto. */
function clavePlazo(e: Envio) {
  const sinMandar = e.sentido === 'salida' && ['pendiente', 'preparando'].includes(e.estado);
  if (e.estado === 'incidencia') return -Infinity;
  return sinMandar && e.plazo_envio ? Date.parse(e.plazo_envio) : sinMandar ? 0 : Number.MAX_SAFE_INTEGER;
}

type Filtro = 'todo' | 'activos' | 'incidencia' | 'sin_confirmar' | 'por_enviar';

export function Envios() {
  const [params, setParams] = useSearchParams();
  const sentido = (params.get('sentido') as SentidoEnvio) || 'entrada';
  const [filtro, setFiltro] = useState<Filtro>('activos');
  const ahora = useAhora(60_000);
  const tostada = useTostada();
  const todos = useDatos(() => api.envios(), [], 60_000);
  const [editando, setEditando] = useState<Envio | null>(null);
  const [ocupado, setOcupado] = useState<number | null>(null);
  const c = todos.datos?.contadores;

  const items = (todos.datos?.items ?? [])
    .filter((e) => e.sentido === sentido)
    .filter((e) => {
      if (filtro === 'todo') return true;
      if (filtro === 'incidencia') return e.estado === 'incidencia';
      if (filtro === 'sin_confirmar') return e.estado === 'entregado';
      if (filtro === 'por_enviar') return ['pendiente', 'preparando'].includes(e.estado);
      return !['confirmado', 'devuelto'].includes(e.estado) && !(e.sentido === 'entrada' && e.estado === 'entregado');
    })
    .sort((a, b) => clavePlazo(a) - clavePlazo(b) || Date.parse(b.creado_en) - Date.parse(a.creado_en));

  function ir(s: SentidoEnvio, f: Filtro) {
    setParams({ sentido: s }, { replace: true });
    setFiltro(f);
  }

  async function guardar(e: Envio, cambios: Partial<Envio>, ok: string) {
    setOcupado(e.id);
    try {
      await api.editarEnvio(e.id, cambios);
      tostada(ok);
      setEditando(null);
      await todos.recargar();
    } catch (err) {
      tostada(textoError(err), true);
    } finally {
      setOcupado(null);
    }
  }

  return (
    <div className="pagina">
      <Cabecera titulo="Envíos" sub="Lo que te llega de tus compras y lo que mandas de tus ventas" />
      {c && (
        <div className="contadores" style={{ marginBottom: 14 }}>
          <button className={`contador${(num(c.por_enviar) ?? 0) > 0 ? ' alerta' : ''}`} aria-pressed={sentido === 'salida' && filtro === 'por_enviar'} onClick={() => ir('salida', 'por_enviar')}>
            <b>{num(c.por_enviar) ?? 0}</b><span>por enviar</span>
          </button>
          <button className="contador" aria-pressed={sentido === 'entrada' && filtro === 'activos'} onClick={() => ir('entrada', 'activos')}>
            <b>{num(c.en_camino_a_mi) ?? 0}</b><span>en camino a ti</span>
          </button>
          <button className={`contador${(num(c.incidencias) ?? 0) > 0 ? ' alerta' : ''}`} aria-pressed={filtro === 'incidencia'} onClick={() => setFiltro('incidencia')}>
            <b>{num(c.incidencias) ?? 0}</b><span>incidencias</span>
          </button>
          <button className="contador" aria-pressed={sentido === 'salida' && filtro === 'sin_confirmar'} onClick={() => ir('salida', 'sin_confirmar')}>
            <b>{num(c.sin_confirmar) ?? 0}</b><span>entregados sin confirmar</span>
          </button>
        </div>
      )}

      <div className="fila separa" style={{ marginBottom: 12 }}>
        <div className="segmentos" role="tablist" aria-label="Sentido">
          <button role="tab" aria-pressed={sentido === 'entrada'} aria-selected={sentido === 'entrada'} onClick={() => ir('entrada', 'activos')}>Me llegan</button>
          <button role="tab" aria-pressed={sentido === 'salida'} aria-selected={sentido === 'salida'} onClick={() => ir('salida', 'activos')}>Mando yo</button>
        </div>
        <select className="entrada" style={{ width: 'auto', minHeight: 38 }} value={filtro} onChange={(e) => setFiltro(e.target.value as Filtro)} aria-label="Filtro">
          <option value="activos">Abiertos</option>
          <option value="todo">Todos</option>
          <option value="incidencia">Con incidencia</option>
          {sentido === 'salida' && <option value="por_enviar">Por enviar</option>}
          {sentido === 'salida' && <option value="sin_confirmar">Sin confirmar</option>}
        </select>
      </div>

      {todos.error && <CajaError error={todos.error} reintentar={todos.recargar} />}
      {!todos.datos && !todos.error && <Cargando alto={110} filas={3} />}
      {todos.datos && items.length === 0 && (
        <Vacio titulo={sentido === 'entrada' ? 'No esperas ningún paquete' : 'No tienes nada que mandar'}>
          <span>{sentido === 'entrada' ? 'Al comprar algo, su envío aparece aquí.' : 'Al marcar una venta como vendida (sin entrega en mano) aparece aquí.'}</span>
        </Vacio>
      )}

      <div className="lista-ops">
        {items.map((e) => {
          const plazo = e.plazo_envio ? Date.parse(e.plazo_envio) - ahora : null;
          const sinMandar = e.sentido === 'salida' && ['pendiente', 'preparando'].includes(e.estado);
          const urgente = sinMandar && plazo !== null && plazo < 86_400_000;
          const sig = siguiente(e);
          return (
            <article key={e.id} className="bloque pila" style={{ gap: 8, margin: 0, borderColor: urgente ? 'var(--pierde)' : undefined }}>
              <div className="fila" style={{ flexWrap: 'nowrap', gap: 12, alignItems: 'flex-start' }}>
                <Foto src={e.foto} alt={e.titulo} tam={52} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <b className="op-titulo">{e.titulo}</b>
                  <div className="mini secundario">
                    {euros(e.precio)}
                    {e.contraparte_ciudad ? `, ${e.sentido === 'entrada' ? 'desde' : 'a'} ${e.contraparte_ciudad}` : ''}
                  </div>
                </div>
                <span className={`chip ${claseEstado(e.estado)}`}>{ESTADOS_ENVIO[e.estado] ?? e.estado}</span>
              </div>

              {sinMandar && e.plazo_envio && (
                urgente ? (
                  <span className="plazo-urgente" style={{ justifySelf: 'start' }}>
                    {plazo! < 0 ? `Plazo pasado hace ${duracion(-plazo! / 1000)}` : `Mándalo ya: quedan ${duracion(plazo! / 1000)}`}
                  </span>
                ) : (
                  <span className="pequeno">Mándalo antes del <b>{fechaHora(e.plazo_envio)}</b></span>
                )
              )}

              <div className="pequeno secundario">
                {e.transportista || e.seguimiento ? (
                  <>
                    {e.transportista ?? 'Transportista sin poner'}
                    {e.seguimiento && (
                      <>
                        {', '}
                        <button className="boton plano peq" style={{ padding: '0 4px', minHeight: 0, fontWeight: 500 }} onClick={() => navigator.clipboard?.writeText(e.seguimiento!).then(() => tostada('Seguimiento copiado'), () => {})} title="Copiar">
                          <span className="cifra">{e.seguimiento}</span>
                        </button>
                      </>
                    )}
                  </>
                ) : (
                  <span className="tenue">Sin transportista ni seguimiento</span>
                )}
              </div>
              <div className="mini tenue">
                {e.confirmado_en ? `Confirmado ${haceCuanto(e.confirmado_en, ahora)}` : e.entregado_en ? `Entregado ${haceCuanto(e.entregado_en, ahora)}` : e.enviado_en ? `Enviado ${haceCuanto(e.enviado_en, ahora)}` : `Creado ${haceCuanto(e.creado_en, ahora)}`}
                {e.notas ? `. ${e.notas}` : ''}
              </div>
              <div className="fila">
                {sig && (
                  <button className={`boton peq ${urgente ? 'primario' : ''}`} disabled={ocupado === e.id} onClick={() => sig[0] === 'enviado' && !e.seguimiento ? setEditando({ ...e, estado: 'enviado' }) : guardar(e, { estado: sig[0] }, ESTADOS_ENVIO[sig[0]])}>
                    {ocupado === e.id && <span className="girando" />} {sig[1]}
                  </button>
                )}
                <button className="boton peq" onClick={() => setEditando(e)}>Editar</button>
              </div>
            </article>
          );
        })}
      </div>

      <Hoja titulo="Envío" abierta={!!editando} cerrar={() => setEditando(null)}>
        {editando && <FormEnvio e={editando} ocupado={ocupado === editando.id} guardar={(c) => guardar(editando, c, 'Envío guardado')} />}
      </Hoja>
    </div>
  );
}

function FormEnvio({ e, ocupado, guardar }: { e: Envio; ocupado: boolean; guardar: (c: Partial<Envio>) => void }) {
  const [estado, setEstado] = useState<EstadoEnvio>(e.estado);
  const [transportista, setTransportista] = useState(e.transportista ?? '');
  const [seguimiento, setSeguimiento] = useState(e.seguimiento ?? '');
  const [coste, setCoste] = useState(num(e.coste) === null ? '' : String(num(e.coste)));
  const [notas, setNotas] = useState(e.notas ?? '');
  const costeN = coste.trim() === '' ? null : Number(coste.replace(',', '.'));
  const valido = costeN === null || Number.isFinite(costeN);
  return (
    <form
      className="pila"
      style={{ gap: 14 }}
      onSubmit={(ev) => {
        ev.preventDefault();
        if (!valido) return;
        guardar({ estado, transportista: transportista.trim() || null, seguimiento: seguimiento.trim() || null, coste: costeN, notas: notas.trim() || null });
      }}
    >
      <p className="secundario"><b>{e.titulo}</b>. {e.sentido === 'entrada' ? 'Te llega de una compra.' : 'Lo mandas tú por una venta.'}</p>
      <label className="campo">
        <span>Estado</span>
        <select className="entrada" value={estado} onChange={(ev) => setEstado(ev.target.value as EstadoEnvio)}>
          {(Object.keys(ESTADOS_ENVIO) as EstadoEnvio[]).map((k) => <option key={k} value={k}>{ESTADOS_ENVIO[k]}</option>)}
        </select>
      </label>
      <div className="rejilla dos">
        <label className="campo">
          <span>Transportista</span>
          <input className="entrada" list="transportistas" value={transportista} onChange={(ev) => setTransportista(ev.target.value)} />
          <datalist id="transportistas">{TRANSPORTISTAS.map((t) => <option key={t} value={t} />)}</datalist>
        </label>
        <label className="campo">
          <span>Nº de seguimiento</span>
          <input className="entrada cifra" value={seguimiento} onChange={(ev) => setSeguimiento(ev.target.value)} autoCapitalize="characters" />
        </label>
      </div>
      <label className="campo">
        <span>Coste</span>
        <div className="entrada-con-unidad"><input className="entrada" inputMode="decimal" value={coste} onChange={(ev) => setCoste(ev.target.value)} /><em>€</em></div>
      </label>
      <label className="campo"><span>Notas</span><textarea className="entrada" rows={2} value={notas} onChange={(ev) => setNotas(ev.target.value)} /></label>
      {!valido && <div className="aviso-error">El coste tiene que ser un número.</div>}
      <button className="boton primario grande" disabled={ocupado || !valido}>{ocupado && <span className="girando" />} Guardar</button>
    </form>
  );
}
