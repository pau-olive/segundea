import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Negociacion as TNeg } from '../api/tipos';
import { CajaError, Cargando, Hoja, textoError, useTostada } from '../componentes/Comunes';
import { Burbujas } from '../componentes/Chat';
import { Foto } from '../componentes/Foto';
import { HojaComprar, HojaOfertar, siguientePeldano, useOfertas } from '../componentes/Ofertar';
import { IcAtras, IcEnviar, IcExterno } from '../componentes/Iconos';
import { ESTADOS_NEG, euros, num } from '../util/formato';
import { useDatos } from '../util/useDatos';
import { claseEstadoNeg } from './Negociaciones';

const TERMINADA = ['cerrada', 'perdida', 'cancelada'];
export const MODOS: Record<string, string> = { borrador: 'modo borrador (no envía solo)', aprobado: 'envía solo lo que apruebas', auto: 'automático' };

export function Negociacion() {
  const { id = '' } = useParams();
  const tostada = useTostada();
  const d = useDatos(() => api.negociacion(id), [id], 20_000);
  const [de, setDe] = useState<'vendedor' | 'pau'>('vendedor');
  const [texto, setTexto] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [cancelar, setCancelar] = useState(false);
  const final = useRef<HTMLDivElement>(null);
  const n = d.datos;
  const navegar = useNavigate();
  const [hojaPrecio, setHojaPrecio] = useState<'ofertar' | 'comprar' | null>(null);
  const { ofertas } = useOfertas(n?.anuncio_id ?? '', null, !!n);

  useEffect(() => {
    final.current?.scrollIntoView({ block: 'end' });
  }, [n?.mensajes.length]);

  async function hacer(fn: () => Promise<TNeg>, ok: string) {
    setOcupado(true);
    try {
      d.poner(await fn());
      tostada(ok);
      return true;
    } catch (e) {
      tostada(textoError(e), true);
      return false;
    } finally {
      setOcupado(false);
    }
  }

  async function enviar() {
    if (!n || !texto.trim()) return;
    const bien = await hacer(() => api.mensaje(n.id, texto.trim(), de), de === 'vendedor' ? 'Anotado. El negociador propone respuesta.' : 'Mensaje guardado');
    if (bien) setTexto('');
  }

  if (d.error && !n) return <div className="pagina estrecha"><Volver /><div style={{ marginTop: 16 }}><CajaError error={d.error} reintentar={d.recargar} /></div></div>;
  if (!n) return <div className="pagina estrecha"><Volver /><div style={{ marginTop: 16 }}><Cargando alto={60} filas={4} /></div></div>;

  const terminada = TERMINADA.includes(n.estado);
  const titulo = n.anuncio?.titulo ?? `Trato ${n.id}`;

  return (
    <div className="pagina estrecha">
      <Volver />
      <header className="cabecera" style={{ alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="fila" style={{ gap: 12, flexWrap: 'nowrap', minWidth: 0 }}>
          <Foto src={n.anuncio?.foto ?? n.anuncio?.imagenes?.[0]} nicho={n.anuncio?.nicho} alt={titulo} tam={52} />
          <div style={{ minWidth: 0 }}>
            <h1 style={{ fontSize: '1.3rem' }}>{titulo}</h1>
            <div className="fila mini" style={{ gap: 6, marginTop: 4 }}>
              <span className={`chip ${claseEstadoNeg(n.estado)}`}>{ESTADOS_NEG[n.estado] ?? n.estado}</span>
              <span className="tenue">{MODOS[n.modo] ?? n.modo}</span>
            </div>
          </div>
        </div>
      </header>

      <div className="cifras" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(n.apertura)}</div><div className="rotulo">apertura</div></div>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(n.precio_actual)}</div><div className="rotulo">ahora</div></div>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(n.maximo)}</div><div className="rotulo">máximo</div></div>
        <div><div className="valor" style={{ fontSize: '1.2rem' }}>{euros(n.anuncio?.precio)}</div><div className="rotulo">piden</div></div>
      </div>
      {n.precio_acordado != null && <div className="aviso-ojo" style={{ marginTop: 10 }}>Acordado en <b className="cifra">{euros(n.precio_acordado)}</b>. Haz la compra en Wallapop.</div>}
      {n.motivo_humano && n.estado === 'humano' && <div className="aviso-ojo" style={{ marginTop: 10 }}>La llevas tú: {n.motivo_humano}</div>}
      <div className="fila" style={{ margin: '10px 0' }}>
        <Link to={`/oportunidades/${encodeURIComponent(n.anuncio_id)}`} className="boton peq plano">Ver la oportunidad</Link>
        {n.anuncio?.url && <a href={n.anuncio.url} target="_blank" rel="noreferrer" className="boton peq plano">Abrir chat en Wallapop <IcExterno tam={15} /></a>}
      </div>

      <div className="chat" aria-live="polite">
        <Burbujas mensajes={n.mensajes} ajeno="vendedor" nombreAjeno="Vendedor" nombreBot="Negociador" terminada={terminada} ocupado={ocupado} aprobar={() => hacer(() => api.aprobarMensaje(n.id), 'Mensaje aprobado')} />
        <div ref={final} />
      </div>

      {(() => {
        if (terminada && n.estado !== 'cerrada') return null;
        const sig = ofertas ? siguientePeldano(ofertas, num(n.precio_actual)) : null;
        const precioComprar = num(n.precio_acordado) ?? num(n.precio_actual) ?? num(n.anuncio?.precio);
        return (
          <>
            <div className="op-botones" style={{ padding: '4px 0 12px', gridTemplateColumns: '1fr 1fr' }}>
              {!terminada && (
                <button className="boton ofertar grande" disabled={!ofertas} onClick={() => setHojaPrecio('ofertar')}>
                  Ofertar {sig !== null ? euros(sig) : ''}
                </button>
              )}
              <button className="boton primario grande" onClick={() => setHojaPrecio('comprar')}>Comprar {euros(precioComprar)}</button>
            </div>
            {sig === null && ofertas && !terminada && <p className="tenue mini" style={{ marginTop: -6, marginBottom: 10 }}>Ya estás en el máximo de la escalera.</p>}
            <HojaOfertar
              anuncioId={n.anuncio_id}
              ofertas={ofertas}
              inicial={sig ?? num(ofertas?.maximo)}
              abierta={hojaPrecio === 'ofertar'}
              cerrar={() => setHojaPrecio(null)}
              alHecho={(r) => {
                setHojaPrecio(null);
                tostada('Oferta preparada: revisa el mensaje antes de aprobarlo.');
                if (r.negociacion_id && r.negociacion_id !== n.id) navegar(`/negociaciones/${r.negociacion_id}`);
                else void d.recargar();
              }}
            />
            <HojaComprar
              anuncioId={n.anuncio_id}
              precioDefecto={precioComprar}
              acordado={num(n.precio_acordado) !== null}
              maximo={num(n.maximo)}
              abierta={hojaPrecio === 'comprar'}
              cerrar={() => setHojaPrecio(null)}
              alHecho={() => {
                setHojaPrecio(null);
                tostada('Comprado: en el stock como «en camino» y con su envío creado.');
                void d.recargar();
              }}
            />
          </>
        );
      })()}

      {!terminada ? (
        <div className="redactor">
          <div className="segmentos" role="group" aria-label="Quién escribe">
            <button aria-pressed={de === 'vendedor'} onClick={() => setDe('vendedor')}>Lo que contestó el vendedor</button>
            <button aria-pressed={de === 'pau'} onClick={() => setDe('pau')}>Escribo yo</button>
          </div>
          <form className="redactor-fila" onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
            <textarea
              className="entrada"
              rows={1}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) void enviar(); }}
              placeholder={de === 'vendedor' ? 'Pega aquí la respuesta del vendedor' : 'Tu mensaje'}
              aria-label="Mensaje"
            />
            <button className="boton primario" style={{ width: 48, padding: 0 }} disabled={ocupado || !texto.trim()} aria-label="Guardar mensaje">
              {ocupado ? <span className="girando" /> : <IcEnviar tam={20} />}
            </button>
          </form>
          <div className="fila">
            {n.estado !== 'humano' && <button className="boton peq" disabled={ocupado} onClick={() => hacer(() => api.tomar(n.id), 'Ahora la llevas tú')}>Tomar el chat</button>}
            <button className="boton peq peligro" disabled={ocupado} onClick={() => setCancelar(true)}>Cancelar trato</button>
          </div>
        </div>
      ) : (
        <p className="tenue pequeno" style={{ textAlign: 'center', padding: '12px 0' }}>Este trato está {ESTADOS_NEG[n.estado]?.toLowerCase()}.</p>
      )}

      <Hoja titulo="Cancelar trato" abierta={cancelar} cerrar={() => setCancelar(false)}>
        <p className="secundario">El negociador deja de preparar mensajes para este anuncio.</p>
        <div className="fila" style={{ marginTop: 16 }}>
          <button className="boton primario" disabled={ocupado} onClick={async () => { if (await hacer(() => api.cancelar(n.id), 'Trato cancelado')) setCancelar(false); }}>Cancelar trato</button>
          <button className="boton plano" onClick={() => setCancelar(false)}>Volver</button>
        </div>
      </Hoja>
    </div>
  );
}

function Volver() {
  return <Link className="volver" to="/negociaciones"><IcAtras tam={18} /> Chats</Link>;
}
