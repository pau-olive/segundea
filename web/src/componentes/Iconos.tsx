// Iconos de trazo (24×24), dibujados a mano para no cargar una librería entera.
import type { SVGProps } from 'react';

type P = SVGProps<SVGSVGElement> & { tam?: number };
function Base({ tam = 22, children, ...r }: P) {
  return (
    <svg width={tam} height={tam} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...r}>
      {children}
    </svg>
  );
}
export const IcInicio = (p: P) => <Base {...p}><path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z" /></Base>;
export const IcEtiqueta = (p: P) => <Base {...p}><path d="M3 5a2 2 0 0 1 2-2h6.6a2 2 0 0 1 1.4.6l7.4 7.4a2 2 0 0 1 0 2.8l-6.6 6.6a2 2 0 0 1-2.8 0L3.6 13A2 2 0 0 1 3 11.6z" /><circle cx="8" cy="8" r="1.6" /></Base>;
export const IcMercado = (p: P) => <Base {...p}><path d="M3 20h18" /><path d="M5 16l4-5 4 3 6-8" /><path d="M15 6h4v4" /></Base>;
export const IcChat = (p: P) => <Base {...p}><path d="M4 5h16v11H9l-5 4z" /><path d="M8 9.5h8M8 12.5h5" /></Base>;
export const IcMas = (p: P) => <Base {...p}><circle cx="5" cy="12" r="1.3" /><circle cx="12" cy="12" r="1.3" /><circle cx="19" cy="12" r="1.3" /></Base>;
export const IcCaja = (p: P) => <Base {...p}><path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z" /><path d="M3 7.5 12 12l9-4.5M12 12v9" /></Base>;
export const IcCuentas = (p: P) => <Base {...p}><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M8 7h8M8 11h8M8 15h3M14 15h2M8 18h3M14 18h2" /></Base>;
export const IcChispa = (p: P) => <Base {...p}><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18" /></Base>;
export const IcAjustes = (p: P) => <Base {...p}><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></Base>;
export const IcPulso = (p: P) => <Base {...p}><path d="M3 12h4l2-5 4 10 2-5h6" /></Base>;
export const IcCampana = (p: P) => <Base {...p}><path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" /><path d="M10 20a2 2 0 0 0 4 0" /></Base>;
export const IcBuscar = (p: P) => <Base {...p}><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.5 4.5" /></Base>;
export const IcAtras = (p: P) => <Base {...p}><path d="M15 5l-7 7 7 7" /></Base>;
export const IcCerrar = (p: P) => <Base {...p}><path d="M6 6l12 12M18 6 6 18" /></Base>;
export const IcFiltro = (p: P) => <Base {...p}><path d="M4 6h16M7 12h10M10 18h4" /></Base>;
export const IcFoto = (p: P) => <Base {...p}><rect x="3" y="6" width="18" height="14" rx="2" /><circle cx="12" cy="13" r="3.5" /><path d="M8 6l1.5-2h5L16 6" /></Base>;
export const IcEnviar = (p: P) => <Base {...p}><path d="M4 12 20 4l-6 16-3-7z" /></Base>;
export const IcExterno = (p: P) => <Base {...p}><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></Base>;
export const IcSol = (p: P) => <Base {...p}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6 19 19M19 5l-1.4 1.4M6.4 17.6 5 19" /></Base>;
export const IcLuna = (p: P) => <Base {...p}><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" /></Base>;
export const IcHerramienta = (p: P) => <Base {...p}><path d="M14.5 6.5a4 4 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3z" /><path d="M14.5 6.5 17 4l3 3-2.5 2.5" /></Base>;
export const IcEscaparate = (p: P) => <Base {...p}><path d="M4 9.5 5.5 4h13L20 9.5" /><path d="M4 9.5a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0" /><path d="M5 12v8h14v-8M10 20v-5h4v5" /></Base>;
export const IcCamion = (p: P) => <Base {...p}><path d="M3 6h11v10H3zM14 9.5h3.5L21 13v3h-7" /><circle cx="7" cy="17.5" r="1.8" /><circle cx="17" cy="17.5" r="1.8" /></Base>;
export const IcLibro = (p: P) => <Base {...p}><path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z" /><path d="M5 17a3 3 0 0 1 3-3h11M9 8h6" /></Base>;
