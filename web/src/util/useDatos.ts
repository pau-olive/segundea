import { useCallback, useEffect, useRef, useState } from 'react';

export interface Datos<R> {
  datos: R | undefined;
  error: Error | undefined;
  cargando: boolean;
  recargar: () => Promise<void>;
  poner: (r: R) => void;
}

/**
 * Carga datos de la API y los recarga cuando cambian las dependencias.
 * `cadaMs` vuelve a pedirlos en segundo plano (sin vaciar la pantalla).
 */
export function useDatos<R>(cargar: () => Promise<R>, deps: unknown[], cadaMs?: number): Datos<R> {
  const [datos, setDatos] = useState<R>();
  const [error, setError] = useState<Error>();
  const [cargando, setCargando] = useState(true);
  const turno = useRef(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fn = useCallback(cargar, deps);

  const recargar = useCallback(async () => {
    const mio = ++turno.current;
    setCargando(true);
    try {
      const r = await fn();
      if (mio === turno.current) {
        setDatos(r);
        setError(undefined);
      }
    } catch (e) {
      if (mio === turno.current) setError(e as Error);
    } finally {
      if (mio === turno.current) setCargando(false);
    }
  }, [fn]);

  useEffect(() => {
    void recargar();
    if (!cadaMs) return;
    const t = setInterval(() => {
      if (document.visibilityState === 'visible') void recargar();
    }, cadaMs);
    return () => clearInterval(t);
  }, [recargar, cadaMs]);

  return { datos, error, cargando, recargar, poner: setDatos };
}

/** Reloj que avanza cada `ms` para refrescar textos tipo «hace 3 min». */
export function useAhora(ms = 30_000) {
  const [ahora, setAhora] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return ahora;
}

/** Pasa una imagen a JPEG en base64 (sin prefijo data:), reducida a `max` px de lado. */
export async function imagenABase64(archivo: File, max = 1568): Promise<{ base64: string; vista: string }> {
  const url = URL.createObjectURL(archivo);
  try {
    const img = await new Promise<HTMLImageElement>((ok, mal) => {
      const i = new Image();
      i.onload = () => ok(i);
      i.onerror = () => mal(new Error('No se pudo leer la imagen.'));
      i.src = url;
    });
    const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement('canvas');
    c.width = Math.round(img.naturalWidth * k);
    c.height = Math.round(img.naturalHeight * k);
    c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height);
    const vista = c.toDataURL('image/jpeg', 0.85);
    return { base64: vista.split(',')[1], vista };
  } finally {
    URL.revokeObjectURL(url);
  }
}
