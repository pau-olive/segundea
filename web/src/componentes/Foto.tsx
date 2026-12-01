import { useState } from 'react';

/** Foto del anuncio; si no hay o falla, un dibujo según el nicho (sin cargar nada de fuera). */
export function Foto({ src, nicho, alt, tam }: { src?: string | null; nicho?: string | null; alt: string; tam?: number }) {
  const [mal, setMal] = useState(false);
  const estilo = tam ? { width: tam, height: tam } : undefined;
  if (src && !mal) {
    return (
      <div className="foto" style={estilo}>
        <img src={src} alt={alt} loading="lazy" onError={() => setMal(true)} />
      </div>
    );
  }
  return (
    <div className="foto" style={estilo} role="img" aria-label={alt}>
      <Dibujo nicho={nicho} texto={alt} />
    </div>
  );
}

function Dibujo({ nicho }: { nicho?: string | null; texto: string }) {
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice" style={{ background: 'var(--superficie-2)' }}>
      <g fill="none" stroke="var(--tenue)" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round">
        {nicho === 'moviles' ? (
          <>
            <rect x="34" y="18" width="32" height="64" rx="6" />
            <path d="M46 24h8" />
            <circle cx="50" cy="74" r="2" />
          </>
        ) : nicho === 'lego' ? (
          <>
            <rect x="22" y="44" width="56" height="30" rx="3" />
            <rect x="28" y="34" width="12" height="10" rx="2" />
            <rect x="44" y="34" width="12" height="10" rx="2" />
            <rect x="60" y="34" width="12" height="10" rx="2" />
          </>
        ) : nicho !== 'consolas' ? (
          <>
            <path d="M22 36 50 24l28 12v30L50 78 22 66z" />
            <path d="M22 36l28 12 28-12M50 48v30" />
          </>
        ) : (
          <>
            <path d="M24 42c0-6 5-10 11-10h30c6 0 11 4 11 10l4 20c1 6-6 10-11 5l-7-6H38l-7 6c-5 5-12 1-11-5z" />
            <path d="M33 44v8M29 48h8" />
            <circle cx="63" cy="46" r="2" />
            <circle cx="69" cy="51" r="2" />
          </>
        )}
      </g>
    </svg>
  );
}
