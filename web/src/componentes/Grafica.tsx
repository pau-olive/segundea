// Gráfica de líneas/barras sobre uPlot (≈ 50 kB, rápida en móvil).
import { useEffect, useRef } from 'react';
import uPlot, { type AlignedData, type Options } from 'uplot';
import 'uplot/dist/uPlot.min.css';

export interface SerieGrafica {
  nombre: string;
  color: string; // nombre de variable CSS, p. ej. '--serie-a'
  valores: (number | null)[];
  barras?: boolean;
  eje?: 'izq' | 'der';
  unidad?: string;
}

function variable(nombre: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(nombre).trim() || '#888';
}

/** El lienzo no entiende color-mix: '#17734a' → 'rgba(23,115,74,0.35)'. */
function conAlfa(color: string, a: number) {
  const m = /^#([0-9a-f]{6})$/i.exec(color);
  if (!m) return color;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

export function Grafica({ x, series, alto = 240, formatoIzq, formatoDer }: {
  x: number[]; // segundos unix
  series: SerieGrafica[];
  alto?: number;
  formatoIzq?: (v: number) => string;
  formatoDer?: (v: number) => string;
}) {
  const caja = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = caja.current;
    if (!el || x.length === 0) return;
    let grafica: uPlot | null = null;

    const crear = () => {
      grafica?.destroy();
      const tinta2 = variable('--tinta-2');
      const linea = variable('--linea-suave');
      const hayDer = series.some((s) => s.eje === 'der');
      const ejeBase = { stroke: tinta2, grid: { stroke: linea, width: 1 }, ticks: { stroke: linea, width: 1 }, font: '12px Barlow, system-ui' };
      const opciones: Options = {
        width: el.clientWidth,
        height: alto,
        padding: [8, 4, 0, 0],
        cursor: { points: { size: 7 }, drag: { x: false, y: false } },
        legend: { show: true, live: true },
        scales: { x: { time: true }, izq: { auto: true }, der: { auto: true, range: (_u, _min, max) => [0, Math.max(1, max * 1.15)] } },
        axes: [
          { ...ejeBase, values: (_u, vs) => vs.map((v) => new Date(v * 1000).toLocaleDateString('es-ES', { day: 'numeric', month: 'short', timeZone: 'Europe/Madrid' })) },
          { ...ejeBase, scale: 'izq', size: 52, values: (_u, vs) => vs.map((v) => (formatoIzq ? formatoIzq(v) : String(v))) },
          ...(hayDer ? [{ ...ejeBase, scale: 'der', side: 1, size: 40, grid: { show: false }, values: (_u: uPlot, vs: number[]) => vs.map((v) => (formatoDer ? formatoDer(v) : String(v))) }] : []),
        ],
        series: [
          { label: 'Fecha', value: (_u, v) => (v == null ? '—' : new Date(v * 1000).toLocaleDateString('es-ES', { day: 'numeric', month: 'short', timeZone: 'Europe/Madrid' })) },
          ...series.map((s) => {
            const color = variable(s.color);
            return {
              label: s.nombre,
              scale: s.eje === 'der' ? 'der' : 'izq',
              stroke: color,
              width: s.barras ? 0 : 2,
              fill: s.barras ? conAlfa(color, 0.35) : undefined,
              paths: s.barras ? uPlot.paths.bars!({ size: [0.5, 14] }) : undefined,
              points: { show: false },
              spanGaps: true,
              value: (_u: uPlot, v: number | null) => (v == null ? '—' : `${Math.round(v * 10) / 10}${s.unidad ?? ''}`),
            };
          }),
        ],
      };
      const datos = [x, ...series.map((s) => s.valores)] as AlignedData;
      grafica = new uPlot(opciones, datos, el);
    };

    crear();
    const ro = new ResizeObserver(() => grafica?.setSize({ width: el.clientWidth, height: alto }));
    ro.observe(el);
    // Cambio de tema: volver a leer los colores.
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const obs = new MutationObserver(crear);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    mq.addEventListener('change', crear);
    return () => {
      ro.disconnect();
      obs.disconnect();
      mq.removeEventListener('change', crear);
      grafica?.destroy();
    };
  }, [x, series, alto, formatoIzq, formatoDer]);

  return <div className="grafica" ref={caja} />;
}
