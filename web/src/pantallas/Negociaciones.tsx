import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { ConversacionVentaCorta, EstadoAtencion, EstadoNegociacion, NegociacionCorta } from '../api/tipos';
import { textoUltimo } from '../componentes/Chat';
import { CajaError, Cabecera, Cargando, Vacio } from '../componentes/Comunes';
import { Foto } from '../componentes/Foto';
import { ESTADOS_NEG, euros, haceCuanto } from '../util/formato';
import { useAhora, useDatos, type Datos } from '../util/useDatos';

const ACTIVAS: EstadoNegociacion[] = ['preparada', 'preguntando', 'ofertado', 'contraoferta', 'humano'];
const TE_TOCA: EstadoNegociacion[] = ['preparada', 'contraoferta', 'humano'];

export const ESTADOS_ATENCION: Record<EstadoAtencion, string> = {
  abierta: 'Abierta',
  oferta: 'Con oferta',
  acordada: 'Acordada',
  vendida: 'Vendida',
  humano: 'La llevas tú',
  cerrada: 'Cerrada',
};
const ATENCION_ACTIVA: EstadoAtencion[] = ['abierta', 'oferta', 'acordada', 'humano'];

export function claseEstadoNeg(e: string) {
  if (e === 'cerrada' || e === 'vendida' || e === 'acordada') return 'buena';
  if (e === 'perdida' || e === 'cancelada') return '';
  if (TE_TOCA.includes(e as EstadoNegociacion) || e === 'oferta') return 'ojo';
  return '';
}

/** «Chats»: Compro (negociaciones con vendedores) y Vendo (compradores de nuestros anuncios). */
export function Negociaciones() {
  const [params, setParams] = useSearchParams();
  const pestana = params.get('pestana') === 'vendo' ? 'vendo' : 'compro';
  const [vista, setVista] = useState<'activas' | 'cerradas' | 'todas'>('activas');
  const ahora = useAhora();
  const compro = useDatos(() => api.negociaciones(), [], 30_000);
  const vendo = useDatos(() => api.atencion(), [], 30_000);

  const nCompro = (compro.datos?.items ?? []).filter((n) => TE_TOCA.includes(n.estado)).length;
  const nVendo = (vendo.datos?.items ?? []).filter((c) => c.pendiente_aprobar || c.estado === 'humano').length;

  return (
    <div className="pagina estrecha">
      <Cabecera titulo="Chats" sub="Nada se envía ni se compra sin tu visto bueno" />
      <div className="segmentos" role="tablist" aria-label="Chats" style={{ marginBottom: 10 }}>
        <button role="tab" aria-selected={pestana === 'compro'} aria-pressed={pestana === 'compro'} onClick={() => setParams({}, { replace: true })}>
          Compro{nCompro ? <span className="n">{nCompro} te tocan</span> : null}
        </button>
        <button role="tab" aria-selected={pestana === 'vendo'} aria-pressed={pestana === 'vendo'} onClick={() => setParams({ pestana: 'vendo' }, { replace: true })}>
          Vendo{nVendo ? <span className="n">{nVendo} te tocan</span> : null}
        </button>
      </div>
      <div className="segmentos" role="group" aria-label="Filtrar" style={{ marginBottom: 12, justifySelf: 'start', width: 'fit-content' }}>
        <button aria-pressed={vista === 'activas'} onClick={() => setVista('activas')}>Abiertos</button>
        <button aria-pressed={vista === 'cerradas'} onClick={() => setVista('cerradas')}>Terminados</button>
        <button aria-pressed={vista === 'todas'} onClick={() => setVista('todas')}>Todos</button>
      </div>

      {pestana === 'compro' ? <ListaCompro d={compro} vista={vista} ahora={ahora} /> : <ListaVendo d={vendo} vista={vista} ahora={ahora} />}
    </div>
  );
}

function ListaCompro({ d, vista, ahora }: { d: Datos<{ items: NegociacionCorta[] }>; vista: string; ahora: number }) {
  const items = (d.datos?.items ?? [])
    .filter((n) => (vista === 'activas' ? ACTIVAS.includes(n.estado) : vista === 'cerradas' ? !ACTIVAS.includes(n.estado) : true))
    .sort((a, b) => Number(TE_TOCA.includes(b.estado)) - Number(TE_TOCA.includes(a.estado)) || Date.parse(b.actualizada_en) - Date.parse(a.actualizada_en));
  if (d.error) return <CajaError error={d.error} reintentar={d.recargar} />;
  if (!d.datos) return <Cargando alto={70} filas={4} />;
  if (items.length === 0)
    return (
      <Vacio titulo={vista === 'activas' ? 'No negocias con nadie ahora' : 'Nada por aquí'}>
        <span>Desde un chollo, pulsa Negociar o Ofertar para empezar.</span>
        <Link to="/oportunidades" className="boton">Ver chollos</Link>
      </Vacio>
    );
  return (
    <div className="lista-neg">
      {items.map((n) => (
        <Link key={n.id} to={`/negociaciones/${n.id}`}>
          <Foto src={n.foto} alt={n.titulo} tam={52} />
          <div style={{ minWidth: 0 }}>
            <b style={{ display: 'block', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{n.titulo}</b>
            <div className="ultimo">{textoUltimo(n.ultimo_mensaje) ?? 'Sin mensajes'}</div>
            <div className="fila mini" style={{ gap: 6, marginTop: 4 }}>
              <span className={`chip ${claseEstadoNeg(n.estado)}`}>{TE_TOCA.includes(n.estado) ? `Te toca: ${(ESTADOS_NEG[n.estado] ?? n.estado).toLowerCase()}` : ESTADOS_NEG[n.estado] ?? n.estado}</span>
              <span className="tenue">{haceCuanto(n.actualizada_en, ahora)}</span>
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div className="cifra" style={{ fontWeight: 650, fontSize: '1.1rem' }}>{euros(n.precio_acordado ?? n.precio_actual)}</div>
            <div className="mini tenue">máx. {euros(n.maximo)}</div>
          </div>
        </Link>
      ))}
    </div>
  );
}

function ListaVendo({ d, vista, ahora }: { d: Datos<{ items: ConversacionVentaCorta[] }>; vista: string; ahora: number }) {
  const items = (d.datos?.items ?? [])
    .filter((c) => (vista === 'activas' ? ATENCION_ACTIVA.includes(c.estado) : vista === 'cerradas' ? !ATENCION_ACTIVA.includes(c.estado) : true))
    .sort((a, b) => Number(!!b.pendiente_aprobar || b.estado === 'humano') - Number(!!a.pendiente_aprobar || a.estado === 'humano') || Date.parse(b.actualizada_en) - Date.parse(a.actualizada_en));
  if (d.error) return <CajaError error={d.error} reintentar={d.recargar} />;
  if (!d.datos) return <Cargando alto={70} filas={4} />;
  if (items.length === 0)
    return (
      <Vacio titulo={vista === 'activas' ? 'Ningún comprador escribiendo' : 'Nada por aquí'}>
        <span>Cuando alguien escriba en tus anuncios, el bot le contesta y el chat sale aquí.</span>
        <Link to="/venta" className="boton">Ver lo que tienes a la venta</Link>
      </Vacio>
    );
  return (
    <div className="lista-neg">
      {items.map((c) => {
        const toca = c.pendiente_aprobar || c.estado === 'humano';
        return (
          <Link key={c.id} to={`/atencion/${c.id}`}>
            <Foto src={c.foto} alt={c.titulo} tam={52} />
            <div style={{ minWidth: 0 }}>
              <b style={{ display: 'block', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{c.titulo}</b>
              <div className="ultimo">{c.comprador ? `${c.comprador}: ` : ''}{textoUltimo(c.ultimo_mensaje) ?? 'Sin mensajes'}</div>
              <div className="fila mini" style={{ gap: 6, marginTop: 4 }}>
                <span className={`chip ${toca ? 'ojo' : claseEstadoNeg(c.estado)}`}>
                  {c.pendiente_aprobar ? 'Te toca: aprobar respuesta' : ESTADOS_ATENCION[c.estado] ?? c.estado}
                </span>
                <span className="tenue">{haceCuanto(c.actualizada_en, ahora)}</span>
              </div>
            </div>
            <div style={{ textAlign: 'right' }}>
              <div className="cifra" style={{ fontWeight: 650, fontSize: '1.1rem' }}>{euros(c.precio_acordado ?? c.precio_ofrecido ?? c.precio_publicado)}</div>
              <div className="mini tenue">{c.precio_acordado != null ? 'acordado' : c.precio_ofrecido != null ? 'ofrece' : 'publicado'}</div>
            </div>
          </Link>
        );
      })}
    </div>
  );
}
