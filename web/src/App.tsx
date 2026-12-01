import { useEffect, type ReactNode } from 'react';
import { createHashRouter, Navigate, RouterProvider, useLocation, useNavigate } from 'react-router-dom';
import { alSinPermiso, sesion } from './api/cliente';
import { ProveedorTostadas } from './componentes/Comunes';
import { Marco } from './componentes/Marco';
import { Ajustes } from './pantallas/Ajustes';
import { Asistente } from './pantallas/Asistente';
import { Atencion } from './pantallas/Atencion';
import { Contabilidad } from './pantallas/Contabilidad';
import { Correcciones } from './pantallas/Correcciones';
import { Cuentas } from './pantallas/Cuentas';
import { DetalleOportunidad } from './pantallas/DetalleOportunidad';
import { Entrar } from './pantallas/Entrar';
import { Envios } from './pantallas/Envios';
import { FichaMercado } from './pantallas/FichaMercado';
import { Inicio } from './pantallas/Inicio';
import { Mercado } from './pantallas/Mercado';
import { Negociacion } from './pantallas/Negociacion';
import { Negociaciones } from './pantallas/Negociaciones';
import { Oportunidades } from './pantallas/Oportunidades';
import { Salud } from './pantallas/Salud';
import { Stock } from './pantallas/Stock';
import { Venta } from './pantallas/Venta';

/** Sin token se va a «Entrar»; si la API dice 401, también. */
function ConSesion({ children }: { children: ReactNode }) {
  const navegar = useNavigate();
  const { pathname } = useLocation();
  useEffect(() => {
    const fuera = () => {
      sesion.salir();
      navegar('/entrar?motivo=401', { replace: true });
    };
    alSinPermiso.addEventListener('401', fuera);
    return () => alSinPermiso.removeEventListener('401', fuera);
  }, [navegar]);
  if (!sesion.hayToken) return <Navigate to={`/entrar?volver=${encodeURIComponent(pathname)}`} replace />;
  return <>{children}</>;
}

// HashRouter: funciona aunque la API no reenvíe las rutas de la web a index.html.
const rutas = createHashRouter([
  { path: '/entrar', element: <Entrar /> },
  {
    path: '/',
    element: (
      <ConSesion>
        <Marco />
      </ConSesion>
    ),
    children: [
      { index: true, element: <Inicio /> },
      { path: 'oportunidades', element: <Oportunidades /> },
      { path: 'oportunidades/:id', element: <DetalleOportunidad /> },
      { path: 'mercado', element: <Mercado /> },
      { path: 'mercado/:id', element: <FichaMercado /> },
      { path: 'negociaciones', element: <Negociaciones /> },
      { path: 'negociaciones/:id', element: <Negociacion /> },
      { path: 'atencion/:id', element: <Atencion /> },
      { path: 'stock', element: <Stock /> },
      { path: 'venta', element: <Venta /> },
      { path: 'envios', element: <Envios /> },
      { path: 'cuentas', element: <Cuentas /> },
      { path: 'contabilidad', element: <Contabilidad /> },
      { path: 'asistente', element: <Asistente /> },
      { path: 'correcciones', element: <Correcciones /> },
      { path: 'ajustes', element: <Ajustes /> },
      { path: 'salud', element: <Salud /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
], {
  future: { v7_relativeSplatPath: true, v7_fetcherPersist: true, v7_normalizeFormMethod: true, v7_partialHydration: true, v7_skipActionErrorRevalidation: true },
});

export function App() {
  return (
    <ProveedorTostadas>
      <RouterProvider router={rutas} future={{ v7_startTransition: true }} />
    </ProveedorTostadas>
  );
}
