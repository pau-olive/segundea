import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { FalloApi } from '../api/cliente';
import { duracion } from '../util/formato';

export function Cargando({ alto = 120, filas = 1 }: { alto?: number; filas?: number }) {
  return (
    <div className="pila" aria-busy="true" aria-label="Cargando">
      {Array.from({ length: filas }, (_, i) => (
        <div key={i} className="esqueleto" style={{ height: alto }} />
      ))}
    </div>
  );
}

export function textoError(e: unknown): string {
  if (e instanceof FalloApi) {
    if (e.estado === 429 && e.reintentarEnSeg) return `${e.message} Puedes volver a probar en ${duracion(e.reintentarEnSeg)}.`;
    return e.message;
  }
  return e instanceof Error ? e.message : 'Algo ha fallado.';
}

export function CajaError({ error, reintentar }: { error: unknown; reintentar?: () => void }) {
  return (
    <div className="aviso-error" role="alert">
      <span>{textoError(error)}</span>
      {reintentar && (
        <button className="boton peq" onClick={reintentar}>
          Reintentar
        </button>
      )}
    </div>
  );
}

export function Vacio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className="vacio">
      <strong>{titulo}</strong>
      {children}
    </div>
  );
}

export function Cabecera({ titulo, sub, children }: { titulo: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="cabecera">
      <div>
        <h1>{titulo}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {children && <div className="fila">{children}</div>}
    </header>
  );
}

export function Hoja({ titulo, abierta, cerrar, children }: { titulo: string; abierta: boolean; cerrar: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!abierta) return;
    const tecla = (e: KeyboardEvent) => e.key === 'Escape' && cerrar();
    document.addEventListener('keydown', tecla);
    const antes = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    return () => {
      document.removeEventListener('keydown', tecla);
      antes?.focus?.();
    };
  }, [abierta, cerrar]);
  if (!abierta) return null;
  return (
    <>
      <div className="velo" onClick={cerrar} />
      <div className="hoja" role="dialog" aria-modal="true" aria-label={titulo} tabIndex={-1} ref={ref}>
        <div className="hoja-titulo">
          <h2>{titulo}</h2>
          <button className="boton-icono" onClick={cerrar} aria-label="Cerrar">
            ✕
          </button>
        </div>
        {children}
      </div>
    </>
  );
}

// ───── Avisos flotantes ─────
type Tostada = { texto: string; mala?: boolean; id: number };
const CtxTostada = createContext<(texto: string, mala?: boolean) => void>(() => {});
export const useTostada = () => useContext(CtxTostada);

export function ProveedorTostadas({ children }: { children: ReactNode }) {
  const [t, setT] = useState<Tostada | null>(null);
  const mostrar = useCallback((texto: string, mala?: boolean) => {
    const id = Date.now();
    setT({ texto, mala, id });
    setTimeout(() => setT((x) => (x?.id === id ? null : x)), mala ? 6000 : 3200);
  }, []);
  return (
    <CtxTostada.Provider value={mostrar}>
      {children}
      {t && (
        <div className={`tostada${t.mala ? ' mala' : ''}`} role="status" aria-live="polite">
          {t.texto}
        </div>
      )}
    </CtxTostada.Provider>
  );
}
