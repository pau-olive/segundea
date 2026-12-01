// Lo que Pau ha corregido al sistema, con lo aprendido de cada corrección y el botón de deshacer.
import { useState } from 'react';
import { api } from '../api/cliente';
import type { Correccion } from '../api/tipos';
import { Cabecera, CajaError, Cargando, textoError, useTostada, Vacio } from '../componentes/Comunes';
import { PROBLEMAS, TEXTO_TIPO } from '../componentes/Corregir';
import { IcExterno } from '../componentes/Iconos';
import { euros, fecha, fechaHora } from '../util/formato';
import { useDatos } from '../util/useDatos';

const NOMBRE_PROBLEMA = Object.fromEntries(PROBLEMAS);

export function queDice(c: Correccion): string {
  const v = c.valor ?? {};
  switch (c.tipo) {
    case 'ficha':
      return `Es ${v.nombre ?? c.ficha_nombre ?? `la ficha ${v.ficha_id}`}${v.grado ? `, grado ${v.grado}` : ''}`;
    case 'grado':
      return `Estado real: grado ${v.grado}`;
    case 'problema':
      return NOMBRE_PROBLEMA[String(v.problema)] ?? String(v.problema);
    case 'venta_falsa':
      return 'No fue una venta';
    case 'precio_venta':
      return `Se vendió a ${euros(v.precio)}`;
    case 'precio_ficha':
      return `${c.ficha_nombre ?? 'Ficha'} grado ${v.grado}: vale ${euros(v.precio)}${c.caduca_en ? (c.caducada ? ' (caducado)' : ` hasta el ${fecha(c.caduca_en)}`) : ''}`;
    case 'chollo_falso':
      return 'No es un chollo';
  }
  return c.tipo;
}

export function Correcciones() {
  const tostada = useTostada();
  const [deshechas, setDeshechas] = useState(false);
  const d = useDatos(() => api.correcciones({ deshechas, limit: 300 }), [deshechas]);
  const [quitando, setQuitando] = useState<number | null>(null);

  async function deshacer(c: Correccion) {
    setQuitando(c.id);
    try {
      await api.deshacerCorreccion(c.id);
      tostada('Deshecha: vuelvo a lo que decía el sistema y recalculo.');
      void d.recargar();
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setQuitando(null);
    }
  }

  return (
    <div className="pagina estrecha">
      <Cabecera titulo="Correcciones" sub="Lo que le has corregido al sistema. Manda sobre las reglas y se aplica sola a anuncios casi iguales.">
        <label className="casilla pequeno">
          <input type="checkbox" checked={deshechas} onChange={(e) => setDeshechas(e.target.checked)} />
          <span>Ver también las deshechas</span>
        </label>
      </Cabecera>
      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!d.datos && !d.error && <Cargando alto={70} filas={4} />}
      {d.datos && d.datos.items.length === 0 && (
        <Vacio titulo="Aún no has corregido nada">
          <p className="secundario pequeno">Usa «Corregir» en un chollo, en su detalle, en las ventas en que se basa o en la ficha de mercado.</p>
        </Vacio>
      )}
      {d.datos && d.datos.items.length > 0 && (
        <div className="pila" style={{ gap: 10 }}>
          {d.datos.items.map((c) => (
            <div key={c.id} className="bloque" style={{ opacity: c.aplicada ? 1 : 0.55 }}>
              <div className="fila separa" style={{ gap: 10, alignItems: 'flex-start' }}>
                <div style={{ minWidth: 0 }}>
                  <div className="pequeno secundario">{TEXTO_TIPO[c.tipo] ?? c.tipo} · {fechaHora(c.creada_en)}</div>
                  <div style={{ fontWeight: 600 }}>{queDice(c)}</div>
                  {c.titulo && (
                    <div className="pequeno">
                      {c.titulo}
                      {c.url && (
                        <a href={c.url} target="_blank" rel="noreferrer" style={{ marginLeft: 6 }} aria-label="Ver en Wallapop">
                          <IcExterno tam={12} />
                        </a>
                      )}
                    </div>
                  )}
                  {c.motivo && <div className="secundario pequeno">«{c.motivo}»</div>}
                  <div className="fila mini tenue" style={{ gap: 10, marginTop: 4 }}>
                    {c.aprendidos > 0 && <span>aplicada a {c.aprendidos} anuncio{c.aprendidos === 1 ? '' : 's'} parecido{c.aprendidos === 1 ? '' : 's'}</span>}
                    {!c.aplicada && <span>deshecha {fechaHora(c.deshecha_en)}</span>}
                  </div>
                </div>
                {c.aplicada && (
                  <button className="boton plano peq" disabled={quitando === c.id} onClick={() => deshacer(c)}>
                    Deshacer
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
