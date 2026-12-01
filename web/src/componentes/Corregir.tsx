// «Corregir»: Pau le dice al sistema en qué se ha equivocado (ficha, estado, problema, venta, precio, chollo).
// La corrección manda (la renormalización no la pisa) y el sistema aprende de ella para anuncios casi iguales.
import { useEffect, useState } from 'react';
import { api } from '../api/cliente';
import type { FichaResumen, TipoCorreccion } from '../api/tipos';
import { euros } from '../util/formato';
import { Hoja, textoError, useTostada } from './Comunes';

export interface ContextoCorregir {
  anuncioId?: string | null;
  titulo?: string | null;
  fichaId?: number | null;
  fichaNombre?: string | null;
  grado?: string | null;
  /** es una venta detectada (anuncio terminado): «no fue venta» / «se vendió a otro precio» */
  esVenta?: boolean;
  /** es una oportunidad: «no es un chollo» */
  esOportunidad?: boolean;
  /** solo el precio de la ficha (pantalla de mercado) */
  soloPrecio?: boolean;
}

export const TEXTO_TIPO: Record<TipoCorreccion, string> = {
  ficha: 'Es otro producto',
  grado: 'Otro estado',
  problema: 'Tiene un problema',
  venta_falsa: 'No fue una venta',
  precio_venta: 'Se vendió a otro precio',
  precio_ficha: 'Precio real de la ficha',
  chollo_falso: 'No es un chollo',
};

export const PROBLEMAS: [string, string][] = [
  ['roto', 'Roto / avería'],
  ['tienda', 'Tienda o compraventa'],
  ['estafa', 'Estafa'],
  ['accesorio', 'Es un accesorio'],
  ['no_es_producto', 'No es el producto'],
  ['otro_pais', 'De otro país'],
  ['incompleto', 'Incompleto'],
  ['icloud', 'Bloqueado (iCloud/cuenta)'],
  ['para_piezas', 'Para piezas'],
  ['ninguno', 'No tiene ningún problema'],
];

const GRADOS = ['A', 'B', 'C', 'D'];

function tiposDe(c: ContextoCorregir): TipoCorreccion[] {
  if (c.soloPrecio) return ['precio_ficha'];
  const t: TipoCorreccion[] = [];
  if (c.esOportunidad) t.push('chollo_falso');
  if (c.anuncioId) t.push('ficha', 'grado', 'problema');
  if (c.esVenta && c.anuncioId) t.push('venta_falsa', 'precio_venta');
  if (c.fichaId) t.push('precio_ficha');
  return t;
}

/** Buscador de fichas sobre /api/mercado/fichas?q= */
export function SelectorFicha({ elegida, poner }: { elegida: FichaResumen | null; poner: (f: FichaResumen | null) => void }) {
  const [q, setQ] = useState('');
  const [items, setItems] = useState<FichaResumen[]>([]);
  useEffect(() => {
    if (q.trim().length < 2) {
      setItems([]);
      return;
    }
    let vivo = true;
    const t = setTimeout(() => {
      api.fichas(q.trim(), undefined, 12).then((r) => vivo && setItems(r.items)).catch(() => vivo && setItems([]));
    }, 250);
    return () => {
      vivo = false;
      clearTimeout(t);
    };
  }, [q]);
  if (elegida)
    return (
      <div className="fila separa bloque" style={{ padding: '8px 12px' }}>
        <span>
          <b>{elegida.nombre}</b> <span className="tenue mini">{elegida.nicho}</span>
        </span>
        <button type="button" className="boton plano peq" onClick={() => poner(null)}>Cambiar</button>
      </div>
    );
  return (
    <div className="pila" style={{ gap: 6 }}>
      <input className="entrada" placeholder="Busca el producto: «ps5 slim», «iphone 13 128»…" value={q} onChange={(e) => setQ(e.target.value)} autoFocus aria-label="Buscar ficha" />
      {items.length > 0 && (
        <div className="bloque" style={{ padding: '2px 0', maxHeight: 240, overflowY: 'auto' }}>
          {items.map((f) => (
            <button type="button" key={f.id} className="boton plano" style={{ width: '100%', justifyContent: 'space-between', borderRadius: 0 }} onClick={() => poner(f)}>
              <span>{f.nombre}</span>
              <span className="tenue mini">{f.nicho}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function HojaCorregir({ ctx, abierta, cerrar, alHecho }: { ctx: ContextoCorregir; abierta: boolean; cerrar: () => void; alHecho?: () => void }) {
  const tostada = useTostada();
  const tipos = tiposDe(ctx);
  const [tipo, setTipo] = useState<TipoCorreccion>(tipos[0] ?? 'grado');
  const [ficha, setFicha] = useState<FichaResumen | null>(null);
  const [grado, setGrado] = useState<string>('');
  const [problema, setProblema] = useState('');
  const [precio, setPrecio] = useState('');
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);
  useEffect(() => {
    if (!abierta) return;
    setTipo(tiposDe(ctx)[0] ?? 'grado');
    setFicha(null);
    setGrado(ctx.grado ?? '');
    setProblema('');
    setPrecio('');
    setMotivo('');
  }, [abierta, ctx.anuncioId, ctx.fichaId]); // eslint-disable-line react-hooks/exhaustive-deps

  const n = Number(precio.replace(',', '.'));
  const precioOk = Number.isFinite(n) && n > 0;
  const listo =
    (tipo === 'ficha' && ficha) ||
    (tipo === 'grado' && grado) ||
    (tipo === 'problema' && problema) ||
    ((tipo === 'precio_venta') && precioOk) ||
    (tipo === 'precio_ficha' && precioOk && grado) ||
    tipo === 'venta_falsa' ||
    tipo === 'chollo_falso';

  async function enviar() {
    if (!listo) return;
    const valor: Record<string, unknown> = {};
    if (tipo === 'ficha' && ficha) {
      valor.ficha_id = ficha.id;
      if (grado && grado !== ctx.grado) valor.grado = grado;
    }
    if (tipo === 'grado') valor.grado = grado;
    if (tipo === 'problema') valor.problema = problema;
    if (tipo === 'precio_venta') valor.precio = n;
    if (tipo === 'precio_ficha') Object.assign(valor, { ficha_id: ctx.fichaId, grado, precio: n });
    setEnviando(true);
    try {
      await api.corregir({ tipo, anuncio_id: tipo === 'precio_ficha' ? ctx.anuncioId ?? null : ctx.anuncioId, valor, motivo: motivo.trim() || null });
      tostada('Corregido. Recalculo el precio y las oportunidades; lo tendré en cuenta para los anuncios parecidos.');
      cerrar();
      alHecho?.();
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Hoja titulo="Corregir" abierta={abierta} cerrar={cerrar}>
      <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
        {(ctx.titulo || ctx.fichaNombre) && (
          <p className="secundario pequeno" style={{ margin: 0 }}>
            {ctx.titulo ?? ''}{ctx.titulo && ctx.fichaNombre ? ' · ' : ''}{ctx.fichaNombre ? <b>{ctx.fichaNombre}</b> : null}
            {ctx.grado ? ` · grado ${ctx.grado}` : ''}
          </p>
        )}
        {tipos.length > 1 && (
          <div className="pila" style={{ gap: 6 }} role="group" aria-label="Qué está mal">
            {tipos.map((t) => (
              <button type="button" key={t} className={`boton${tipo === t ? ' primario' : ' plano'}`} aria-pressed={tipo === t} onClick={() => setTipo(t)} style={{ justifyContent: 'flex-start' }}>
                {TEXTO_TIPO[t]}
              </button>
            ))}
          </div>
        )}

        {tipo === 'ficha' && (
          <>
            <SelectorFicha elegida={ficha} poner={setFicha} />
            <div className="fila" style={{ gap: 8 }}>
              <span className="pequeno secundario">Y su estado (opcional):</span>
              <div className="segmentos" role="group" aria-label="Grado">
                {GRADOS.map((g) => <button type="button" key={g} aria-pressed={grado === g} onClick={() => setGrado(grado === g ? '' : g)}>{g}</button>)}
              </div>
            </div>
          </>
        )}
        {(tipo === 'grado' || tipo === 'precio_ficha') && (
          <div className="pila" style={{ gap: 6 }}>
            <span className="pequeno secundario">{tipo === 'grado' ? 'Estado real' : 'Para el estado'}</span>
            <div className="segmentos" role="group" aria-label="Grado">
              {GRADOS.map((g) => <button type="button" key={g} aria-pressed={grado === g} onClick={() => setGrado(g)}>{g}</button>)}
            </div>
            <span className="tenue mini">A = como nuevo · B = buen estado · C = marcas de uso · D = muy usado</span>
          </div>
        )}
        {tipo === 'problema' && (
          <div className="fila" style={{ gap: 6, flexWrap: 'wrap' }} role="group" aria-label="Problema">
            {PROBLEMAS.map(([v, t]) => (
              <button type="button" key={v} className={`chip${problema === v ? ' mala' : ''}`} aria-pressed={problema === v} onClick={() => setProblema(v)}>{t}</button>
            ))}
          </div>
        )}
        {(tipo === 'precio_venta' || tipo === 'precio_ficha') && (
          <label className="campo">
            <span>{tipo === 'precio_venta' ? 'Precio al que se vendió' : `Valor real de ${ctx.fichaNombre ?? 'la ficha'} (manda 30 días)`}</span>
            <div className="entrada-con-unidad">
              <input className="entrada cifra" inputMode="decimal" value={precio} onChange={(e) => setPrecio(e.target.value)} aria-label="Precio en euros" />
              <em>€</em>
            </div>
          </label>
        )}
        {tipo === 'venta_falsa' && <p className="secundario pequeno">Esa desaparición no contará como venta. Si el vendedor acumula ventas falsas, sus demás desapariciones pesarán menos.</p>}

        <label className="campo">
          <span>Motivo {tipo === 'chollo_falso' ? '(¿por qué no lo es?)' : '(opcional)'}</span>
          <textarea className="entrada" rows={2} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder={tipo === 'chollo_falso' ? 'p. ej. el precio de mercado está inflado' : ''} />
        </label>
        <button className="boton primario grande" disabled={!listo || enviando}>
          {enviando ? 'Guardando…' : tipo === 'precio_ficha' && precioOk ? `Guardar ${euros(n)}` : 'Guardar corrección'}
        </button>
      </form>
    </Hoja>
  );
}

/** Botón «Corregir» con su hoja. */
export function BotonCorregir({ peq = true, texto = 'Corregir', alHecho, ...ctx }: ContextoCorregir & { peq?: boolean; texto?: string; alHecho?: () => void }) {
  const [abierta, setAbierta] = useState(false);
  return (
    <>
      <button type="button" className={`boton plano${peq ? ' peq' : ''}`} onClick={(e) => { e.preventDefault(); e.stopPropagation(); setAbierta(true); }}>
        {texto}
      </button>
      <HojaCorregir ctx={ctx} abierta={abierta} cerrar={() => setAbierta(false)} alHecho={alHecho} />
    </>
  );
}
