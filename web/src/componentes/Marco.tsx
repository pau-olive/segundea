import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { api, MODO_SIMULADO } from '../api/cliente';
import { num } from '../util/formato';
import { useDatos } from '../util/useDatos';
import { Hoja } from './Comunes';
import * as I from './Iconos';

type Tema = 'auto' | 'light' | 'dark';
function leerTema(): Tema {
  try {
    return (localStorage.getItem('segundea_tema') as Tema) || 'auto';
  } catch {
    return 'auto';
  }
}
export function aplicarTema(t: Tema) {
  if (t === 'auto') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', t);
}

function SelectorTema() {
  const [tema, setTema] = useState<Tema>(leerTema);
  useEffect(() => {
    aplicarTema(tema);
    try {
      localStorage.setItem('segundea_tema', tema);
    } catch {
      /* nada */
    }
  }, [tema]);
  return (
    <div className="segmentos" role="group" aria-label="Tema">
      {(
        [
          ['auto', 'Auto'],
          ['light', 'Claro'],
          ['dark', 'Oscuro'],
        ] as const
      ).map(([v, t]) => (
        <button key={v} aria-pressed={tema === v} onClick={() => setTema(v)}>
          {t}
        </button>
      ))}
    </div>
  );
}

export function LogoMarca({ tam = 26 }: { tam?: number }) {
  return (
    <svg width={tam} height={tam} viewBox="0 0 64 64" aria-hidden="true">
      <path d="M8 14a6 6 0 0 1 6-6h22l20 20-24 28L8 32z" fill="var(--etiqueta)" stroke="var(--tinta)" strokeWidth="4" strokeLinejoin="round" />
      <circle cx="20" cy="20" r="5" fill="var(--tinta)" />
    </svg>
  );
}

interface Enlace {
  a: string;
  texto: string;
  corto?: string;
  icono: ReactNode;
  cuenta?: number;
}

export function Marco() {
  const { pathname } = useLocation();
  const [mas, setMas] = useState(false);
  const resumen = useDatos(() => api.resumen(), [], 60_000);
  useEffect(() => setMas(false), [pathname]);

  const nuevas = num(resumen.datos?.hoy.nuevas) ?? 0;
  const tratos = num(resumen.datos?.negociaciones_activas) ?? 0;
  const avisos = num(resumen.datos?.avisos_sin_leer) ?? 0;
  const env = resumen.datos?.envios;
  const enviosUrgentes = (num(env?.por_enviar) ?? 0) + (num(env?.incidencias) ?? 0);

  const principales: Enlace[] = [
    { a: '/', texto: 'Inicio', icono: <I.IcInicio />, cuenta: avisos },
    { a: '/oportunidades', texto: 'Chollos', icono: <I.IcEtiqueta />, cuenta: nuevas },
    { a: '/mercado', texto: 'Mercado', icono: <I.IcMercado /> },
    { a: '/negociaciones', texto: 'Chats', icono: <I.IcChat />, cuenta: tratos },
    { a: '/venta', texto: 'A la venta', corto: 'Venta', icono: <I.IcEscaparate /> },
  ];
  const envios: Enlace = { a: '/envios', texto: 'Envíos', icono: <I.IcCamion />, cuenta: enviosUrgentes };
  const resto: Enlace[] = [
    envios,
    { a: '/stock', texto: 'Stock', icono: <I.IcCaja /> },
    { a: '/cuentas', texto: 'Cuentas', icono: <I.IcCuentas /> },
    { a: '/contabilidad', texto: 'Contabilidad', icono: <I.IcLibro /> },
    { a: '/asistente', texto: 'Asistente', icono: <I.IcChispa /> },
    { a: '/correcciones', texto: 'Correcciones', icono: <span aria-hidden="true" style={{ fontSize: 18, width: 22, textAlign: 'center' }}></span> },
    { a: '/ajustes', texto: 'Ajustes', icono: <I.IcAjustes /> },
    { a: '/salud', texto: 'Salud', icono: <I.IcPulso /> },
  ];
  const enResto = resto.some((e) => pathname.startsWith(e.a));

  return (
    <div className="marco">
      <aside className="lateral">
        <NavLink to="/" className="marca">
          <LogoMarca /> Segundea
        </NavLink>
        <nav aria-label="Secciones">
          {principales.map((e) => (
            <NavLink key={e.a} to={e.a} end={e.a === '/'} className={({ isActive }) => (isActive ? 'activo' : '')}>
              {e.icono}
              {e.texto}
              {e.cuenta ? <span className="cuenta">{e.cuenta}</span> : null}
            </NavLink>
          ))}
          <NavLink to={envios.a} className={({ isActive }) => (isActive ? 'activo' : '')}>
            {envios.icono}
            {envios.texto}
            {envios.cuenta ? <span className="cuenta urgente">{envios.cuenta}</span> : null}
          </NavLink>
          <hr />
          {resto.slice(1).map((e) => (
            <NavLink key={e.a} to={e.a} className={({ isActive }) => (isActive ? 'activo' : '')}>
              {e.icono}
              {e.texto}
            </NavLink>
          ))}
        </nav>
        <div className="pie">
          <SelectorTema />
          {MODO_SIMULADO && <span>Modo simulado: datos de prueba</span>}
        </div>
      </aside>

      <main className="contenido">
        <Outlet />
      </main>

      <nav className="inferior" aria-label="Secciones">
        {principales.map((e) => (
          <NavLink key={e.a} to={e.a} end={e.a === '/'} className={({ isActive }) => (isActive ? 'activo' : '')}>
            {e.icono}
            {e.corto ?? e.texto}
            {e.cuenta ? <span className="punto">{e.cuenta > 99 ? '99+' : e.cuenta}</span> : null}
          </NavLink>
        ))}
        <button className={enResto ? 'activo' : ''} onClick={() => setMas(true)} aria-haspopup="dialog" aria-label={enviosUrgentes ? `Más (${enviosUrgentes} envíos urgentes)` : 'Más'}>
          <I.IcMas />
          Más
          {enviosUrgentes ? <span className="punto urgente">{enviosUrgentes}</span> : null}
        </button>
      </nav>

      <Hoja titulo="Más" abierta={mas} cerrar={() => setMas(false)}>
        <div className="menu-mas">
          {resto.map((e) => (
            <NavLink key={e.a} to={e.a} style={{ position: 'relative' }}>
              {e.icono}
              {e.texto}
              {e.cuenta ? <span className="punto urgente" style={{ top: 6, left: 'auto', right: 8 }}>{e.cuenta}</span> : null}
            </NavLink>
          ))}
        </div>
        <div style={{ marginTop: 16 }}>
          <SelectorTema />
        </div>
        {MODO_SIMULADO && <p className="tenue mini" style={{ marginTop: 10 }}>Modo simulado: datos de prueba</p>}
      </Hoja>
    </div>
  );
}
