// Piezas pequeñas con significado propio en Segundea.
import type { Grado, Num } from '../api/tipos';
import { eurosSigno, GRADOS, num, nombreBandera, banderaMala } from '../util/formato';

/** Etiqueta de precio amarilla: siempre el beneficio. */
export function Etiqueta({ beneficio, grande }: { beneficio: Num; grande?: boolean }) {
  const n = num(beneficio) ?? 0;
  return (
    <span className={`etiqueta${grande ? ' grande' : ''}${n < 0 ? ' negativa' : ''}`} title="Beneficio estimado">
      {eurosSigno(beneficio)}
    </span>
  );
}

export function SelloGrado({ grado }: { grado: Grado | string | null | undefined }) {
  if (!grado) return null;
  return (
    <span className={`grado g-${grado}`} title={`Grado ${grado}: ${GRADOS[grado] ?? ''}`}>
      {grado}
    </span>
  );
}

export function Nota({ nota }: { nota: Num }) {
  const n = Math.round(num(nota) ?? 0);
  return (
    <span className={`nota ${n >= 70 ? 'alta' : n >= 45 ? 'media' : ''}`} title="Nota (0–100): cuanto más alta, mejor">
      {n}
    </span>
  );
}

export function Banderas({ banderas }: { banderas: string[] | null | undefined }) {
  if (!banderas?.length) return null;
  return (
    <div className="fila" style={{ gap: 4 }}>
      {banderas.map((b) => (
        <span key={b} className={`chip${banderaMala(b) ? ' mala' : ''}`}>
          {nombreBandera(b)}
        </span>
      ))}
    </div>
  );
}

export function ChipConfianza({ confianza }: { confianza: string | null | undefined }) {
  if (!confianza) return <span className="chip">sin datos</span>;
  const c = confianza === 'alta' ? 'buena' : confianza === 'baja' ? 'mala' : 'ojo';
  return <span className={`chip ${c}`}>Confianza {confianza}</span>;
}

export function ChipRiesgo({ riesgo }: { riesgo: string }) {
  const c = riesgo === 'bajo' ? 'buena' : riesgo === 'alto' ? 'mala' : 'ojo';
  return <span className={`chip ${c}`}>Riesgo {riesgo}</span>;
}
