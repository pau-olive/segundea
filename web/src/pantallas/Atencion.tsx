import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { ConversacionVenta } from '../api/tipos';
import { Burbujas } from '../componentes/Chat';
import { CajaError, Cargando, Hoja, textoError, useTostada } from '../componentes/Comunes';
import { Foto } from '../componentes/Foto';
import { IcAtras, IcEnviar, IcExterno } from '../componentes/Iconos';
import { SelloGrado } from '../componentes/Piezas';
import { euros } from '../util/formato';
import { useDatos } from '../util/useDatos';
import { claseEstadoNeg, ESTADOS_ATENCION } from './Negociaciones';

const TERMINADAS = ['vendida', 'cerrada'];
const ACCIONES: Record<string, string> = {
  responder: 'El bot propone una respuesta',
  aceptar_oferta: 'El bot propone aceptar la oferta',
  contraofertar: 'El bot propone una contraoferta',
  humano: 'El bot no sabe qué contestar: te toca a ti',
};

/** Chat con un comprador de uno de nuestros anuncios («Chats» → «Vendo»). */
export function Atencion() {
  const { id = '' } = useParams();
  const tostada = useTostada();
  const d = useDatos(() => api.conversacionVenta(id), [id], 20_000);
  const [de, setDe] = useState<'comprador' | 'pau'>('comprador');
  const [texto, setTexto] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [cerrar, setCerrar] = useState(false);
  const final = useRef<HTMLDivElement>(null);
  const c = d.datos;
  useEffect(() => {
    final.current?.scrollIntoView({ block: 'end' });
  }, [c?.mensajes?.length]);

  async function hacer(fn: () => Promise<ConversacionVenta>, ok: string) {
    setOcupado(true);
    try {
      const r = await fn();
      d.poner(r);
      tostada(r.propuesta?.accion ? ACCIONES[r.propuesta.accion] ?? ok : ok);
      return true;
    } catch (e) {
      tostada(textoError(e), true);
      return false;
    } finally {
      setOcupado(false);
    }
  }

  if (d.error && !c) return <div className="pagina estrecha"><Volver /><div style={{ marginTop: 16 }}><CajaError error={d.error} reintentar={d.recargar} /></div></div>;
  if (!c) return <div className="pagina estrecha"><Volver /><div style={{ marginTop: 16 }}><Cargando alto={60} filas={4} /></div></div>;

  const terminada = TERMINADAS.includes(c.estado);
  const s = c.stock;
  const titulo = s?.ficha_nombre ?? s?.titulo ?? `Chat ${c.id}`;
  const url = s?.plataformas?.find((p) => p.url)?.url;

  return (
    <div className="pagina estrecha">
      <Volver />
      <header className="cabecera" style={{ alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="fila" style={{ gap: 12, flexWrap: 'nowrap', minWidth: 0 }}>
          <Foto src={s?.foto} alt={titulo} tam={52} />
          <div style={{ minWidth: 0 }}>
            <h1 style={{ fontSize: '1.3rem' }}>{titulo}</h1>
            <div className="fila mini" style={{ gap: 6, marginTop: 4 }}>
              {s?.grado && <SelloGrado grado={s.grado} />}
              <span className={`chip ${claseEstadoNeg(c.estado)}`}>{ESTADOS_ATENCION[c.estado] ?? c.estado}</span>
              <span className="tenue">{c.comprador ?? 'Comprador'} en {c.plataforma}</span>
            </div>
          </div>
        </div>
      </header>

      <div className="cifras" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(s?.precio_publicado)}</div><div className="rotulo">publicado</div></div>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(c.precio_ofrecido)}</div><div className="rotulo">ofrece</div></div>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(c.precio_acordado)}</div><div className="rotulo">acordado</div></div>
      </div>
      {c.motivo_humano && c.estado === 'humano' && <div className="aviso-ojo" style={{ marginTop: 10 }}>La llevas tú: {c.motivo_humano}</div>}
      {c.estado === 'acordada' && <div className="aviso-ojo" style={{ marginTop: 10 }}>Acordado en <b className="cifra">{euros(c.precio_acordado)}</b>. Cuando se venda, márcalo en «A la venta».</div>}
      <div className="fila" style={{ margin: '10px 0' }}>
        <Link to="/venta" className="boton peq plano">Ver en «A la venta»</Link>
        {url && <a href={url} target="_blank" rel="noreferrer" className="boton peq plano">Abrir el anuncio <IcExterno tam={15} /></a>}
      </div>

      <div className="chat" aria-live="polite">
        <Burbujas mensajes={c.mensajes ?? []} ajeno="comprador" nombreAjeno={c.comprador ?? 'Comprador'} nombreBot="Bot" terminada={terminada} ocupado={ocupado} aprobar={() => hacer(() => api.aprobarAtencion(c.id), 'Respuesta aprobada: sale a su hora')} />
        <div ref={final} />
      </div>

      {!terminada ? (
        <div className="redactor">
          <div className="segmentos" role="group" aria-label="Quién escribe">
            <button aria-pressed={de === 'comprador'} onClick={() => setDe('comprador')}>Lo que escribió el comprador</button>
            <button aria-pressed={de === 'pau'} onClick={() => setDe('pau')}>Escribo yo</button>
          </div>
          <form
            className="redactor-fila"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!texto.trim()) return;
              if (await hacer(() => api.mensajeAtencion(c.id, texto.trim(), de), de === 'comprador' ? 'Anotado' : 'Mensaje guardado: sale a su hora')) setTexto('');
            }}
          >
            <textarea className="entrada" rows={1} value={texto} onChange={(e) => setTexto(e.target.value)} placeholder={de === 'comprador' ? 'Pega aquí lo que escribió el comprador' : 'Tu respuesta'} aria-label="Mensaje" />
            <button className="boton primario" style={{ width: 48, padding: 0 }} disabled={ocupado || !texto.trim()} aria-label="Guardar mensaje">
              {ocupado ? <span className="girando" /> : <IcEnviar tam={20} />}
            </button>
          </form>
          <div className="fila">
            {c.estado !== 'humano' && <button className="boton peq" disabled={ocupado} onClick={() => hacer(() => api.tomarAtencion(c.id), 'Ahora lo llevas tú')}>Tomar el chat</button>}
            <button className="boton peq peligro" disabled={ocupado} onClick={() => setCerrar(true)}>Cerrar chat</button>
          </div>
        </div>
      ) : (
        <p className="tenue pequeno" style={{ textAlign: 'center', padding: '12px 0' }}>Este chat está {(ESTADOS_ATENCION[c.estado] ?? c.estado).toLowerCase()}.</p>
      )}

      <Hoja titulo="Cerrar chat" abierta={cerrar} cerrar={() => setCerrar(false)}>
        <p className="secundario">El bot deja de contestar en este chat y los borradores pendientes no se envían.</p>
        <div className="fila" style={{ marginTop: 16 }}>
          <button className="boton primario" disabled={ocupado} onClick={async () => { if (await hacer(() => api.cerrarAtencion(c.id), 'Chat cerrado')) setCerrar(false); }}>Cerrar chat</button>
          <button className="boton plano" onClick={() => setCerrar(false)}>Volver</button>
        </div>
      </Hoja>
    </div>
  );
}

function Volver() {
  return <Link className="volver" to="/negociaciones?pestana=vendo"><IcAtras tam={18} /> Chats</Link>;
}
