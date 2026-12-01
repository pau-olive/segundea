import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/barlow/400.css';
import '@fontsource/barlow/500.css';
import '@fontsource/barlow/600.css';
import '@fontsource/barlow/700.css';
import '@fontsource/barlow-semi-condensed/500.css';
import '@fontsource/barlow-semi-condensed/600.css';
import '@fontsource/barlow-semi-condensed/700.css';
import './estilos.css';
import { App } from './App';
import { aplicarTema } from './componentes/Marco';

try {
  const t = localStorage.getItem('segundea_tema');
  if (t === 'light' || t === 'dark') aplicarTema(t);
} catch {
  /* sin almacenamiento */
}

createRoot(document.getElementById('raiz')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
