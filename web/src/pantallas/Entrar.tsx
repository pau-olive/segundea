import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { MODO_SIMULADO, sesion } from '../api/cliente';
import { LogoMarca } from '../componentes/Marco';

export function Entrar() {
  const [params] = useSearchParams();
  const navegar = useNavigate();
  const [usuario, setUsuario] = useState('');
  const [clave, setClave] = useState('');
  const [probando, setProbando] = useState(false);
  const [error, setError] = useState(params.get('motivo') === '401' ? 'La sesión ha caducado. Vuelve a entrar.' : '');
  const [demo, setDemo] = useState(false);

  // Modo demo del servidor (SEGUNDEA_DEMO=1): se rellenan las credenciales de ejemplo del .env.example
  useEffect(() => {
    if (MODO_SIMULADO) return;
    fetch('/api/salud')
      .then((r) => r.json())
      .then((d) => {
        if (d && d.demo) {
          setDemo(true);
          setUsuario((u) => u || 'demo');
          setClave((c) => c || 'demo');
        }
      })
      .catch(() => undefined);
  }, []);

  async function entrar(e: FormEvent) {
    e.preventDefault();
    if ((!usuario.trim() || !clave) && !MODO_SIMULADO) {
      setError('Escribe tu usuario y tu contraseña.');
      return;
    }
    setProbando(true);
    setError('');
    try {
      if (MODO_SIMULADO) sesion.guardar('simulado', '');
      else {
        const r = await fetch('/api/entrar', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ usuario, clave }),
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || `El servidor respondió ${r.status}.`);
        sesion.guardar(d.token, '');
      }
      navegar(params.get('volver') || '/', { replace: true });
    } catch (err) {
      sesion.salir();
      setError(err instanceof TypeError ? 'No llego a la API. Revisa la URL o la conexión.' : (err as Error).message);
    } finally {
      setProbando(false);
    }
  }

  return (
    <div className="entrar">
      <form onSubmit={entrar}>
        <div className="marca">
          <LogoMarca tam={40} /> Segundea
        </div>
        <p className="secundario">Radar de segunda mano: qué comprar, a cuánto y cuánto vas a ganar.</p>
        <label className="campo">
          <span>Usuario</span>
          <input className="entrada" autoComplete="username" autoCapitalize="none" value={usuario} onChange={(e) => setUsuario(e.target.value)} autoFocus />
        </label>
        <label className="campo">
          <span>Contraseña</span>
          <input className="entrada" type="password" autoComplete="current-password" value={clave} onChange={(e) => setClave(e.target.value)} />
          <small>La sesión se queda guardada en este navegador.</small>
        </label>
        {error && <div className="aviso-error" role="alert">{error}</div>}
        <button className="boton primario ancho" disabled={probando}>
          {probando ? <span className="girando" /> : null}
          {probando ? 'Comprobando…' : 'Entrar'}
        </button>
        {MODO_SIMULADO && <p className="tenue pequeno">Modo simulado: cualquier usuario vale.</p>}
        {demo && <p className="tenue pequeno">Modo demo: usuario «demo», contraseña «demo». Todos los anuncios son inventados.</p>}
      </form>
    </div>
  );
}
