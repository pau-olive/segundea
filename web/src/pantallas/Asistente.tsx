import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import { api, hablarAsistente } from '../api/cliente';
import { Cabecera, textoError } from '../componentes/Comunes';
import { IcEnviar, IcFoto, IcHerramienta } from '../componentes/Iconos';
import { imagenABase64 } from '../util/useDatos';

interface Mensaje {
  rol: 'user' | 'assistant';
  texto: string;
  herramientas: string[];
  foto?: string;
  error?: string;
}

const CLAVE_CONV = 'segundea_conversacion';
const SUGERENCIAS = ['¿Qué chollos hay hoy que merezcan la pena?', '¿A cuánto se vende una Switch OLED en buen estado?', '¿Cómo voy este mes frente a lo estimado?', '¿Qué tratos tengo pendientes de contestar?'];

const NOMBRES_HERRAMIENTA: Record<string, string> = {
  buscar_oportunidades: 'Mirando las oportunidades',
  estimar: 'Calculando el precio de mercado',
  identificar: 'Identificando el producto',
  identificar_foto: 'Mirando la foto',
  simular: 'Simulando la compra',
  cuentas: 'Revisando las cuentas',
  stock: 'Revisando el stock',
  negociaciones: 'Revisando los tratos',
};

function leerConv() {
  try {
    return localStorage.getItem(CLAVE_CONV) ?? '';
  } catch {
    return '';
  }
}
function guardarConv(c: string) {
  try {
    if (c) localStorage.setItem(CLAVE_CONV, c);
    else localStorage.removeItem(CLAVE_CONV);
  } catch {
    /* nada */
  }
}

export function Asistente() {
  const [conv, setConv] = useState(leerConv);
  const [mensajes, setMensajes] = useState<Mensaje[]>([]);
  const [texto, setTexto] = useState('');
  const [foto, setFoto] = useState<{ base64: string; vista: string } | null>(null);
  const [hablando, setHablando] = useState(false);
  const [aviso, setAviso] = useState('');
  const corte = useRef<AbortController>();
  const final = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!conv) return;
    api
      .historialAsistente(conv)
      .then((r) => setMensajes((xs) => (xs.length ? xs : r.mensajes.map((m) => ({ rol: m.rol, texto: m.texto, herramientas: [] })))))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => () => corte.current?.abort(), []);
  useEffect(() => {
    final.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }, [mensajes]);

  function actualizarUltimo(f: (m: Mensaje) => Mensaje) {
    setMensajes((xs) => [...xs.slice(0, -1), f(xs[xs.length - 1])]);
  }

  async function enviar(t = texto) {
    const mensaje = t.trim();
    if ((!mensaje && !foto) || hablando) return;
    setAviso('');
    setMensajes((xs) => [...xs, { rol: 'user', texto: mensaje, herramientas: [], foto: foto?.vista }, { rol: 'assistant', texto: '', herramientas: [] }]);
    setTexto('');
    const adjunta = foto?.base64;
    setFoto(null);
    setHablando(true);
    corte.current = new AbortController();
    await hablarAsistente(
      { ...(conv ? { conversacion: conv } : {}), mensaje: mensaje || '¿Qué es esto y a cuánto se vende?', ...(adjunta ? { foto_base64: adjunta } : {}) },
      (e) => {
        if (e.tipo === 'texto') actualizarUltimo((m) => ({ ...m, texto: m.texto + e.delta }));
        else if (e.tipo === 'herramienta') actualizarUltimo((m) => ({ ...m, herramientas: [...m.herramientas, e.nombre] }));
        else if (e.tipo === 'fin') {
          setConv(e.conversacion);
          guardarConv(e.conversacion);
        } else if (e.tipo === 'error') actualizarUltimo((m) => ({ ...m, error: e.error }));
      },
      corte.current.signal,
    );
    setHablando(false);
  }

  async function elegirFoto(f: File | undefined) {
    if (!f) return;
    try {
      setFoto(await imagenABase64(f));
    } catch (e) {
      setAviso(textoError(e));
    }
  }

  return (
    <div className="pagina estrecha asistente">
      <div>
        <Cabecera titulo="Asistente" sub="Pregunta por precios, chollos, tratos o cuentas. Consulta los datos de Segundea.">
          {mensajes.length > 0 && (
            <button className="boton peq" disabled={hablando} onClick={() => { setMensajes([]); setConv(''); guardarConv(''); }}>
              Nueva conversación
            </button>
          )}
        </Cabecera>
        <div className="chat">
          {mensajes.length === 0 && (
            <div className="vacio">
              <strong>¿Qué quieres saber?</strong>
              <span>Puedes mandar una foto de algo para que lo identifique y lo tase.</span>
              <div className="sugerencias" style={{ marginTop: 6 }}>
                {SUGERENCIAS.map((s) => <button key={s} onClick={() => enviar(s)}>{s}</button>)}
              </div>
            </div>
          )}
          {mensajes.map((m, i) => (
            <Fragment key={i}>
              {m.herramientas.map((h, j) => (
                <span key={j} className="herramienta">
                  <IcHerramienta tam={14} />
                  {NOMBRES_HERRAMIENTA[h] ?? `Usando ${h.replace(/_/g, ' ')}`}
                </span>
              ))}
              {(m.texto || m.foto || m.rol === 'user') && (
                <div className={`burbuja ${m.rol === 'user' ? 'propio' : 'vendedor'} md`} style={{ whiteSpace: 'normal' }}>
                  {m.foto && <img src={m.foto} alt="Foto enviada" style={{ maxWidth: 200, borderRadius: 8, marginBottom: m.texto ? 6 : 0 }} />}
                  {m.rol === 'assistant' ? <TextoMd texto={m.texto} /> : <p style={{ whiteSpace: 'pre-wrap' }}>{m.texto}</p>}
                </div>
              )}
              {m.rol === 'assistant' && !m.texto && !m.error && hablando && i === mensajes.length - 1 && (
                <span className="herramienta"><span className="girando" style={{ width: 12, height: 12 }} /> Pensando…</span>
              )}
              {m.error && <div className="aviso-error" style={{ alignSelf: 'flex-start' }}>{m.error}</div>}
            </Fragment>
          ))}
          <div ref={final} />
        </div>
      </div>

      <div className="redactor">
        {aviso && <div className="aviso-error">{aviso}</div>}
        {foto && (
          <div className="adjunto">
            <img src={foto.vista} alt="Foto adjunta" />
            <button aria-label="Quitar foto" onClick={() => setFoto(null)}>✕</button>
          </div>
        )}
        <form className="redactor-fila" style={{ gridTemplateColumns: 'auto 1fr auto' }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
          <label className="boton" style={{ width: 48, padding: 0 }} aria-label="Adjuntar foto" title="Adjuntar foto">
            <IcFoto tam={20} />
            <input type="file" accept="image/*" hidden onChange={(e) => { void elegirFoto(e.target.files?.[0]); e.target.value = ''; }} />
          </label>
          <textarea
            className="entrada"
            rows={1}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void enviar(); } }}
            placeholder="Escribe tu pregunta"
            aria-label="Pregunta"
          />
          {hablando ? (
            <button type="button" className="boton" style={{ width: 48, padding: 0 }} onClick={() => corte.current?.abort()} aria-label="Parar">■</button>
          ) : (
            <button className="boton primario" style={{ width: 48, padding: 0 }} disabled={!texto.trim() && !foto} aria-label="Enviar">
              <IcEnviar tam={20} />
            </button>
          )}
        </form>
      </div>
    </div>
  );
}

/** Markdown mínimo: párrafos, listas y **negrita**. Sin HTML crudo. */
function TextoMd({ texto }: { texto: string }) {
  const bloques = texto.split(/\n{2,}/);
  return (
    <>
      {bloques.map((b, i) => {
        const lineas = b.split('\n');
        if (lineas.every((l) => /^\s*(\d+\.|[-*•])\s+/.test(l))) {
          const ordenada = /^\s*\d+\./.test(lineas[0]);
          const items = lineas.map((l, j) => <li key={j}>{enLinea(l.replace(/^\s*(\d+\.|[-*•])\s+/, ''))}</li>);
          return ordenada ? <ol key={i} style={{ margin: '6px 0', paddingLeft: 20 }}>{items}</ol> : <ul key={i} style={{ margin: '6px 0', paddingLeft: 20 }}>{items}</ul>;
        }
        return (
          <p key={i}>
            {lineas.map((l, j) => (
              <Fragment key={j}>
                {j > 0 && <br />}
                {enLinea(l)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </>
  );
}

function enLinea(s: string): ReactNode[] {
  return s.split(/(\*\*[^*]+\*\*)/g).map((t, i) => (t.startsWith('**') && t.endsWith('**') ? <strong key={i}>{t.slice(2, -2)}</strong> : t));
}
