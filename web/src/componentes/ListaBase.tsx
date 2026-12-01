import { useState } from 'react';
import { api } from '../api/cliente';
import { euros, fecha } from '../util/formato';
import { useDatos } from '../util/useDatos';
import { BotonCorregir } from './Corregir';
import { IcExterno } from './Iconos';

const FUENTES: Record<string, string> = {
  ventas: 'ventas detectadas', ventas_ajustadas: 'ventas de otros estados, ajustadas',
  mixto: 'ventas y anuncios en venta', pedidos: 'anuncios en venta (precio pedido con descuento)',
};

/** Todos los anuncios en los que se basa el precio de una ficha+grado: vendidos y en venta. Se refresca cada minuto. */
export function ListaBase({ fichaId, grado }: { fichaId: number; grado: string | null | undefined }) {
  const g = grado || 'B';
  const d = useDatos(() => api.comparables(fichaId, g), [fichaId, g], 60_000);
  if (d.error) return <p className="tenue pequeno">No se pudo cargar la lista.</p>;
  if (!d.datos) return <p className="tenue pequeno">Cargando…</p>;
  const items = d.datos.items;
  if (!items.length) return <p className="tenue pequeno">Sin anuncios guardados para este producto y grado.</p>;
  const vendidos = items.filter((a) => a.tipo === 'venta' || a.tipo === 'ebay');
  const fuente = d.datos.precio?.fuente;
  return (
    <div>
      <p className="secundario pequeno" style={{ margin: '6px 0' }}>
        {items.length} anuncios · <b>{vendidos.length} vendidos</b> · {items.length - vendidos.length} en venta
        {fuente ? ` · el precio sale de ${FUENTES[fuente] ?? fuente}` : ''}
      </p>
      <div className="bloque" style={{ padding: '2px 12px', maxHeight: 420, overflowY: 'auto' }}>
        {[...vendidos, ...items.filter((a) => !vendidos.includes(a))].map((a) => (
          <div key={a.id} className="fila separa" style={{ padding: '7px 0', borderBottom: '1px solid var(--borde, #2a332e)', gap: 10 }}>
            <div style={{ minWidth: 0 }}>
              {a.url ? <a href={a.url} target="_blank" rel="noreferrer">{a.titulo ?? a.id} <IcExterno tam={12} /></a> : <span>{a.titulo ?? a.id}</span>}
              <div className="tenue mini">
                {a.tipo === 'venta' ? 'Vendido' : a.tipo === 'en venta' ? 'En venta' : `${a.tipo}`}
                {a.grado ? ` · grado ${a.grado}` : ''}{a.ciudad ? ` · ${a.ciudad}` : ''}
                {a.fecha_venta ? ` · ${fecha(a.fecha_venta)}` : a.publicado_en ? ` · publicado ${fecha(a.publicado_en)}` : ''}
              </div>
            </div>
            <div className="fila" style={{ gap: 6, flexShrink: 0 }}>
              <strong style={{ whiteSpace: 'nowrap' }}>{euros(a.precio_venta ?? a.precio)}</strong>
              {(a.tipo === 'venta' || a.tipo === 'en venta') && (
                <BotonCorregir texto="" anuncioId={a.id} titulo={a.titulo} fichaId={fichaId} grado={a.grado} esVenta={a.tipo === 'venta'} alHecho={d.recargar} />
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Botón que despliega la lista (para las tarjetas). */
export function BotonListaBase({ fichaId, grado }: { fichaId: number | null | undefined; grado: string | null | undefined }) {
  const [abierta, setAbierta] = useState(false);
  if (!fichaId) return null;
  return (
    <div style={{ padding: '0 14px 12px' }}>
      <button className="boton plano peq" onClick={() => setAbierta(!abierta)}>
        {abierta ? 'Ocultar' : 'Ver'} las ventas y anuncios en que se basa
      </button>
      {abierta && <ListaBase fichaId={fichaId} grado={grado} />}
    </div>
  );
}
