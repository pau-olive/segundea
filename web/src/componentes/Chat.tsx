// Burbujas de chat compartidas por «Compro» (negociaciones) y «Vendo» (atención a compradores).
import { fechaHora } from '../util/formato';
import { useTostada } from './Comunes';

export interface MensajeChat {
  de: string;
  texto: string;
  en?: string | null;
  enviado?: boolean;
  aprobado?: boolean;
  obsoleto?: boolean;
  programado_para?: string | null;
}

/** Último borrador del bot pendiente del visto bueno (ni enviado, ni aprobado, ni descartado). */
export function indiceBorrador(ms: MensajeChat[]): number {
  for (let i = ms.length - 1; i >= 0; i--) {
    const m = ms[i];
    if (m.de === 'bot' && !m.enviado && !m.aprobado && !m.obsoleto) return i;
  }
  return -1;
}

/** Texto del último mensaje de una lista: la API lo manda como objeto. */
export function textoUltimo(m: unknown): string | null {
  if (!m) return null;
  if (typeof m === 'string') return m;
  if (typeof m === 'object' && 'texto' in (m as object)) {
    const x = m as MensajeChat;
    const quien = x.de === 'bot' ? 'Bot: ' : x.de === 'pau' ? 'Tú: ' : '';
    return quien + x.texto;
  }
  return null;
}

export function Burbujas({ mensajes, ajeno, nombreAjeno, nombreBot, terminada, ocupado, aprobar }: {
  mensajes: MensajeChat[];
  ajeno: string;
  nombreAjeno: string;
  nombreBot: string;
  terminada: boolean;
  ocupado: boolean;
  aprobar: () => void;
}) {
  const tostada = useTostada();
  const iBorrador = indiceBorrador(mensajes);
  return (
    <>
      {mensajes.length === 0 && <p className="tenue pequeno" style={{ textAlign: 'center' }}>Aún no hay mensajes.</p>}
      {mensajes.map((m, i) => {
        const borrador = i === iBorrador;
        const suyo = m.de === ajeno;
        const pendiente = !suyo && !m.enviado;
        const clase = suyo ? 'vendedor' : pendiente ? 'borrador' : 'propio';
        let estado = '';
        if (!suyo && !m.enviado) {
          if (m.obsoleto) estado = ', descartado';
          else if (m.aprobado) estado = m.programado_para ? `, aprobado: sale ${fechaHora(m.programado_para)}` : ', aprobado: sale a su hora';
          else if (m.de === 'bot') estado = ', borrador sin aprobar';
          else estado = ', sin enviar';
        }
        return (
          <div key={i} className={`burbuja ${clase}`} style={m.obsoleto ? { opacity: 0.55, textDecoration: 'line-through' } : undefined}>
            {m.texto}
            <span className="pie-b">
              {suyo ? nombreAjeno : m.de === 'bot' ? nombreBot : 'Tú'}
              {m.en ? `, ${fechaHora(m.en)}` : ''}
              {estado}
            </span>
            {borrador && !terminada && (
              <div className="fila" style={{ marginTop: 8 }}>
                <button className="boton peq primario" disabled={ocupado} onClick={aprobar}>Aprobar mensaje</button>
                <button className="boton peq" onClick={() => { void navigator.clipboard?.writeText(m.texto).then(() => tostada('Copiado'), () => tostada('No se pudo copiar', true)); }}>Copiar</button>
              </div>
            )}
          </div>
        );
      })}
    </>
  );
}
