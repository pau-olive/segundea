// Ofertar con la cantidad propia de cada anuncio (escalera como atajos) y Comprar con confirmación.
import { useEffect, useState } from 'react';
import { api } from '../api/cliente';
import type { Ofertas, RespuestaAccion } from '../api/tipos';
import { euros, num } from '../util/formato';
import { Hoja, textoError, useTostada } from './Comunes';

/** Siguiente peldaño de la escalera por encima de lo ya ofrecido (o el máximo). */
export function siguientePeldano(o: Ofertas, actual: number | null): number | null {
  const esc = (o.escalera ?? []).map((x) => num(x)).filter((x): x is number => x !== null).sort((a, b) => a - b);
  if (actual === null) return num(o.sugerida) ?? esc[0] ?? null;
  return esc.find((x) => x > actual) ?? null;
}

/** Ofertas y precio acordado del anuncio; se piden al detalle cuando `activo` (p. ej. al abrir una hoja). */
export function useOfertas(anuncioId: string, dadas?: Ofertas | null, activo = true) {
  const [ofertas, setOfertas] = useState<Ofertas | null>(dadas ?? null);
  const [acordado, setAcordado] = useState<number | null>(null);
  const [cargado, setCargado] = useState(false);
  useEffect(() => {
    if (dadas) setOfertas(dadas);
  }, [dadas]);
  useEffect(() => {
    if (!activo || cargado) return;
    let vivo = true;
    api
      .oportunidad(anuncioId)
      .then((d) => {
        if (!vivo) return;
        setOfertas(d.ofertas ?? { sugerida: d.apertura, escalera: [d.apertura, d.maximo], maximo: d.maximo, pedido: d.precio_compra });
        setAcordado(num(d.precio_acordado));
        setCargado(true);
      })
      .catch(() => {});
    return () => {
      vivo = false;
    };
  }, [anuncioId, activo, cargado]);
  return { ofertas, acordado, cargado };
}

function CampoEuros({ valor, poner, autoFocus }: { valor: string; poner: (v: string) => void; autoFocus?: boolean }) {
  return (
    <div className="entrada-con-unidad">
      <input className="entrada cifra" style={{ fontSize: '1.5rem', minHeight: 54 }} inputMode="decimal" value={valor} onChange={(e) => poner(e.target.value)} autoFocus={autoFocus} aria-label="Precio en euros" />
      <em>€</em>
    </div>
  );
}

export function HojaOfertar({ anuncioId, ofertas, inicial, abierta, cerrar, alHecho }: {
  anuncioId: string;
  ofertas: Ofertas | null;
  inicial?: number | null;
  abierta: boolean;
  cerrar: () => void;
  alHecho: (r: RespuestaAccion, precio: number) => void;
}) {
  const tostada = useTostada();
  const [v, setV] = useState('');
  const [pasarMax, setPasarMax] = useState(false);
  const [enviando, setEnviando] = useState(false);
  useEffect(() => {
    if (abierta) {
      const x = inicial ?? num(ofertas?.sugerida);
      setV(x !== null && x !== undefined ? String(Math.round(x)) : '');
      setPasarMax(false);
    }
  }, [abierta, inicial, ofertas]);

  const n = Number(v.replace(',', '.'));
  const valido = Number.isFinite(n) && n > 0;
  const maximo = num(ofertas?.maximo);
  const pedido = num(ofertas?.pedido);
  const pasa = maximo !== null && valido && n > maximo;
  const escalera = (ofertas?.escalera ?? []).map((x) => num(x)).filter((x): x is number => x !== null);

  async function enviar() {
    if (!valido || (pasa && !pasarMax)) return;
    setEnviando(true);
    try {
      const r = await api.accion(anuncioId, 'ofertar', n);
      alHecho(r, n);
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Hoja titulo="Ofertar" abierta={abierta} cerrar={cerrar}>
      <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
        <p className="secundario">El negociador prepara el mensaje con esta cifra. No se envía nada hasta que lo apruebes.</p>
        <CampoEuros valor={v} poner={(x) => { setV(x); setPasarMax(false); }} autoFocus />
        {escalera.length > 0 && (
          <div className="pila" style={{ gap: 6 }}>
            <span className="pequeno secundario">Escalera de este anuncio</span>
            <div className="escalera" role="group" aria-label="Atajos de la escalera">
              {escalera.map((x, i) => (
                <button type="button" key={i} aria-pressed={valido && Math.round(n) === Math.round(x)} onClick={() => { setV(String(Math.round(x))); setPasarMax(false); }}>
                  <b className="cifra">{euros(x)}</b>
                  <small>{i === 0 ? 'apertura' : i === escalera.length - 1 ? 'máximo' : `paso ${i + 1}`}</small>
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="fila pequeno secundario" style={{ gap: 16 }}>
          {pedido !== null && <span>Piden <b className="cifra">{euros(pedido)}</b></span>}
          {maximo !== null && <span>Máximo <b className="cifra">{euros(maximo)}</b></span>}
        </div>
        {pasa && (
          <div className="aviso-error" style={{ display: 'grid' }}>
            <span>Pasa del máximo ({euros(maximo)}): a ese precio ya no sale a cuenta.</span>
            <label className="casilla" style={{ marginTop: 8 }}>
              <input type="checkbox" checked={pasarMax} onChange={(e) => setPasarMax(e.target.checked)} />
              <span>Sí, quiero ofertar {euros(n)} igualmente</span>
            </label>
          </div>
        )}
        <button className="boton primario grande" disabled={!valido || enviando || (pasa && !pasarMax)}>
          {enviando && <span className="girando" />} Ofertar {valido ? euros(n) : ''}
        </button>
      </form>
    </Hoja>
  );
}

export function HojaComprar({ anuncioId, precioDefecto, acordado, maximo, confBaja, abierta, cerrar, alHecho }: {
  anuncioId: string;
  precioDefecto: number | null;
  acordado?: boolean;
  maximo?: number | null;
  confBaja?: boolean;
  abierta: boolean;
  cerrar: () => void;
  alHecho: (r: RespuestaAccion, precio: number) => void;
}) {
  const tostada = useTostada();
  const [v, setV] = useState('');
  const [seguro, setSeguro] = useState(false);
  const [enviando, setEnviando] = useState(false);
  useEffect(() => {
    if (abierta) {
      setV(precioDefecto !== null ? String(Math.round(precioDefecto)) : '');
      setSeguro(false);
    }
  }, [abierta, precioDefecto]);
  const n = Number(v.replace(',', '.'));
  const valido = Number.isFinite(n) && n > 0;
  const pasa = maximo != null && valido && n > maximo;

  async function enviar() {
    if (!valido || !seguro) return;
    setEnviando(true);
    try {
      const r = await api.accion(anuncioId, 'comprar', n);
      alHecho(r, n);
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Hoja titulo="Comprar" abierta={abierta} cerrar={cerrar}>
      <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); void enviar(); }}>
        <p className="secundario">Entra en el stock como «en camino» y se crea el envío que te llega. La compra en Wallapop la haces tú.</p>
        <label className="campo">
          <span>Precio que pagas {acordado ? '(el acordado)' : '(el que piden)'}</span>
          <CampoEuros valor={v} poner={setV} />
        </label>
        {confBaja && <div className="aviso-ojo">Hay menos de 5 ventas comparables: el precio de venta no es fiable.</div>}
        {pasa && <div className="aviso-error">Pasa del máximo recomendado ({euros(maximo)}).</div>}
        <label className="casilla">
          <input type="checkbox" checked={seguro} onChange={(e) => setSeguro(e.target.checked)} />
          <span>Confirmo que lo compro por {valido ? euros(n) : '—'}</span>
        </label>
        <button className="boton primario grande" disabled={!valido || !seguro || enviando}>
          {enviando && <span className="girando" />} Comprar
        </button>
      </form>
    </Hoja>
  );
}
