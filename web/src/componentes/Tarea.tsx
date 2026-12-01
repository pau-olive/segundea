// Botones que crean una tarea en la cola («Actualizar ahora», «Tasar») y siguen su progreso.
import { useEffect, useRef, useState } from 'react';
import { api, FalloApi } from '../api/cliente';
import type { Tarea } from '../api/tipos';
import { duracion } from '../util/formato';
import { textoError } from './Comunes';

export interface EstadoTarea {
  tarea?: Tarea;
  error?: string;
  /** Segundos hasta poder volver a pulsar (429). */
  espera?: number;
  activa: boolean;
}

/** Lanza una tarea y la consulta cada segundo hasta que termina. */
export function useTarea(alTerminar?: (t: Tarea) => void) {
  const [estado, setEstado] = useState<EstadoTarea>({ activa: false });
  const temporizador = useRef<number>();
  const fin = useRef(alTerminar);
  fin.current = alTerminar;

  useEffect(() => () => window.clearTimeout(temporizador.current), []);

  // Cuenta atrás del 429.
  useEffect(() => {
    if (!estado.espera || estado.espera <= 0) return;
    const t = window.setTimeout(() => setEstado((e) => ({ ...e, espera: (e.espera ?? 1) - 1 })), 1000);
    return () => window.clearTimeout(t);
  }, [estado.espera]);

  async function seguir(id: number, intentos = 0) {
    try {
      const t = await api.tarea(id);
      setEstado({ tarea: t, activa: t.estado === 'pendiente' || t.estado === 'en_curso' });
      if (t.estado === 'hecha' || t.estado === 'error') {
        fin.current?.(t);
        return;
      }
      if (intentos > 600) return; // ~10 min: se deja de mirar
      temporizador.current = window.setTimeout(() => seguir(id, intentos + 1), intentos < 20 ? 1000 : 3000);
    } catch (e) {
      setEstado((s) => ({ ...s, activa: false, error: textoError(e) }));
    }
  }

  async function lanzar(crear: () => Promise<{ tarea_id: number }>) {
    window.clearTimeout(temporizador.current);
    setEstado({ activa: true });
    try {
      const { tarea_id } = await crear();
      await seguir(tarea_id);
    } catch (e) {
      if (e instanceof FalloApi && e.estado === 429) {
        setEstado({ activa: false, error: e.message, espera: e.reintentarEnSeg ?? 60 });
      } else {
        setEstado({ activa: false, error: textoError(e) });
      }
    }
  }

  return { ...estado, lanzar, limpiar: () => setEstado({ activa: false }) };
}

const PASOS: Record<string, number> = { pendiente: 10, en_curso: 55, hecha: 100, error: 100 };

export function ProgresoTarea({ e }: { e: EstadoTarea }) {
  if (e.espera && e.espera > 0) {
    return (
      <div className="aviso-ojo" role="status">
        {e.error} Podrás volver a pulsar en <b className="cifra">{duracion(e.espera)}</b>.
      </div>
    );
  }
  if (e.error) return <div className="aviso-error" role="alert">{e.error}</div>;
  if (!e.activa && !e.tarea) return null;
  const t = e.tarea;
  // Si el progreso dice «14 de 31», la barra lo refleja; si no, una aproximación por estado.
  const frac = /(\d+)\s*(?:de|\/)\s*(\d+)/.exec(t?.progreso ?? '');
  const ancho = frac && Number(frac[2]) > 0 ? 15 + (Number(frac[1]) / Number(frac[2])) * 80 : PASOS[t?.estado ?? 'pendiente'];
  if (t?.estado === 'error') return <div className="aviso-error" role="alert">La tarea falló: {t.error ?? 'sin detalle'}</div>;
  if (t?.estado === 'hecha') return null;
  return (
    <div className="progreso" role="status" aria-live="polite">
      <span className="girando" />
      <div style={{ flex: 1 }}>
        <div>{t?.progreso || (t?.estado === 'pendiente' ? 'En cola…' : 'Pidiendo…')}</div>
        <div className="barra-progreso"><i style={{ width: `${ancho}%` }} /></div>
      </div>
    </div>
  );
}
