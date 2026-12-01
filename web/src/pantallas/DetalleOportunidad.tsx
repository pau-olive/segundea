import { BotonCorregir } from '../componentes/Corregir';
import { ListaBase } from '../componentes/ListaBase';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/cliente';
import type { Accion, AnuncioCorto, Arreglo, Estimacion, Via_Desglose } from '../api/tipos';
import { CajaError, Cargando, Hoja, textoError, useTostada } from '../componentes/Comunes';
import { HojaComprar, HojaOfertar } from '../componentes/Ofertar';
import { Foto } from '../componentes/Foto';
import { IcAtras, IcExterno } from '../componentes/Iconos';
import { Banderas, ChipConfianza, ChipRiesgo, Etiqueta, Nota, SelloGrado } from '../componentes/Piezas';
import { dias, euros, eurosSigno, fecha, GRADOS, haceCuanto, n1, nombreNicho, num, pct, pctSigno, ventasMes, notaVentas, textoVendedor, vendedorDudoso } from '../util/formato';
import { useDatos } from '../util/useDatos';

const ESTADO_TEXTO: Record<string, string> = {
  negociando: 'Negociando',
  aprobada: 'Aprobada para comprar',
  comprada: 'Comprada',
  descartada: 'Descartada',
  caducada: 'Caducada (ya no está)',
};

export function DetalleOportunidad() {
  const { id = '' } = useParams();
  const navegar = useNavigate();
  const tostada = useTostada();
  const d = useDatos(() => api.oportunidad(id), [id]);
  const arreglos = useDatos(() => api.arreglos().catch(() => []), []);
  const [hoja, setHoja] = useState<'comprar' | 'ofertar' | 'descartar' | null>(null);
  const [enviando, setEnviando] = useState<Accion | null>(null);

  async function accionar(accion: Accion, precio?: number) {
    setEnviando(accion);
    try {
      const r = await api.accion(id, accion, precio);
      setHoja(null);
      if (accion === 'descartar') {
        tostada('Descartada');
        navegar(-1);
      } else if (accion === 'comprar') {
        tostada('Aprobada: añadida al stock como «en camino». La compra en Wallapop la haces tú.');
        void d.recargar();
      } else {
        tostada('Negociación preparada: revisa el primer mensaje.');
        if (r.negociacion_id) navegar(`/negociaciones/${r.negociacion_id}`);
        else void d.recargar();
      }
    } catch (e) {
      tostada(textoError(e), true);
    } finally {
      setEnviando(null);
    }
  }

  if (d.error && !d.datos) {
    return (
      <div className="pagina estrecha">
        <Volver />
        <div style={{ marginTop: 16 }}><CajaError error={d.error} reintentar={d.recargar} /></div>
      </div>
    );
  }
  if (!d.datos) {
    return (
      <div className="pagina estrecha">
        <Volver />
        <div style={{ marginTop: 16 }}><Cargando alto={160} filas={3} /></div>
      </div>
    );
  }

  const o = d.datos;
  const mercado = o.mercado ?? o.desglose.precio_ref ?? null;
  const confBaja = mercado?.confianza === 'baja' || (num(mercado?.n_comparables) ?? 0) < 5;
  const elegida = o.desglose.elegida ?? o.via;
  const decidida = !['nueva', 'vista'].includes(o.estado);
  const anuncio = o.anuncio;
  const ofertas = o.ofertas ?? { sugerida: o.apertura, escalera: [o.apertura, o.maximo], maximo: o.maximo, pedido: o.precio_compra };
  const sugerida = num(ofertas.sugerida) ?? num(o.apertura);
  const precioCompra = num(o.precio_acordado) ?? num(o.precio_compra);
  const estadoAnuncio = o.estado_anuncio ?? anuncio?.estado;
  const noDisponible = o.disponible === false || (!!estadoAnuncio && !['activo', 'reservado'].includes(String(estadoAnuncio)));

  return (
    <div className="pagina">
      <Volver />

      {noDisponible && (
        <div className="aviso-error" role="alert" style={{ marginTop: 14 }}>
          Ya no está disponible en Wallapop{estadoAnuncio === 'vendido' ? ' (vendido)' : ' (borrado o retirado)'}.
        </div>
      )}
      {!noDisponible && estadoAnuncio === 'reservado' && (
        <div className="aviso-ojo" style={{ marginTop: 14 }}>Reservado en Wallapop: puede que ya lo tenga otro comprador.</div>
      )}

      <section className="detalle-cabeza" style={{ marginTop: 14 }}>
        <Foto src={o.foto ?? anuncio?.imagenes?.[0]} nicho={o.nicho} alt={o.titulo} />
        <div className="pila" style={{ gap: 6, minWidth: 0 }}>
          <h1 style={{ fontSize: '1.45rem' }}>{o.titulo}</h1>
          <div className="fila pequeno secundario" style={{ gap: 6 }}>
            <SelloGrado grado={o.grado} />
            <span>{o.ficha_nombre ?? nombreNicho(o.nicho)}</span>
            {o.grado && <span className="tenue">({GRADOS[o.grado]})</span>}
          </div>
          <div className="pequeno secundario">
            {o.ciudad ?? '—'}
            {num(o.distancia_km) !== null && ` a ${n1(o.distancia_km)} km`}
            {o.envio ? ', con envío' : ', solo en mano'}. Publicado {haceCuanto(o.publicado_en)}.
          </div>
          <div className="pequeno" style={vendedorDudoso(o.vendedor) ? { color: 'var(--pierde)', fontWeight: 600 } : undefined}>
            {textoVendedor(o.vendedor)}
            {o.vendedor?.denuncias ? ` · ${o.vendedor.denuncias} ${o.vendedor.denuncias === 1 ? 'denuncia' : 'denuncias'}` : ''}
          </div>
          <div className="fila" style={{ gap: 6 }}>
            <Nota nota={o.nota} />
            <ChipRiesgo riesgo={o.riesgo} />
            {mercado && <ChipConfianza confianza={mercado.confianza} />}
            {decidida && <span className="chip ojo">{ESTADO_TEXTO[o.estado] ?? o.estado}</span>}
          </div>
          <div className="fila" style={{ gap: 6 }}>
            {o.url && (
              <a className="boton peq plano" style={{ justifySelf: 'start', paddingLeft: 0 }} href={o.url} target="_blank" rel="noreferrer">
                Ver en Wallapop <IcExterno tam={16} />
              </a>
            )}
            <BotonCorregir anuncioId={o.anuncio_id} titulo={o.titulo} fichaId={o.ficha_id} fichaNombre={o.ficha_nombre} grado={o.grado} esOportunidad alHecho={d.recargar} />
          </div>
          {anuncio?.normalizado_por && anuncio.normalizado_por !== 'reglas' && (
            <span className="tenue mini">
              {anuncio.normalizado_por === 'pau' ? 'Corregido por ti' : anuncio.normalizado_por.startsWith('aprendido') ? 'Clasificado por parecido con una corrección tuya' : `Clasificado por ${anuncio.normalizado_por}`}
            </span>
          )}
        </div>
      </section>

      <section className="bloque" style={{ marginTop: 16 }}>
        <div className="fila" style={{ gap: 16, alignItems: 'center' }}>
          <Etiqueta beneficio={o.beneficio} grande />
          <div>
            <div>
              Ofertando <b className="cifra">{euros((o as any).desglose?.ofertando?.compra ?? o.apertura ?? o.precio_compra)}</b> te cuesta{' '}
              <b className="cifra">{euros((o as any).desglose?.ofertando?.coste_total ?? o.precio_compra)}</b> con envío y protección, vendes a{' '}
              <b className="cifra">{euros(o.precio_venta)}</b>
            </div>
            <div className="secundario pequeno">
              Pide {euros(o.precio_compra)}
              {(o as any).desglose?.peor_caso?.beneficio != null ? ` · si pagas lo que pide ganas ${euros((o as any).desglose.peor_caso.beneficio)}` : ''}
            </div>
            <div className="secundario pequeno">
              {pct(o.rentabilidad)} de rentabilidad, se vende en {(o as any).desglose?.tiempo_venta?.limite_inferior ? "más de " : "~"}{dias(o.dias_venta)}{(o as any).desglose?.dias_provisional ? " (provisional: pocos días de datos)" : ""}, {pct(o.prob_14d)} de venderlo en 14 días
            </div>
          </div>
        </div>
        <div style={{ marginTop: 10 }}>
          <Banderas banderas={o.banderas} />
        </div>
        {confBaja && (
          <div className="aviso-ojo" style={{ marginTop: 12 }}>
            Hay menos de 5 ventas comparables: el precio de venta es poco fiable y no se recomienda comprar.
          </div>
        )}
      </section>

      <section className="seccion">
        <h2>Las dos vías</h2>
        <div className="vias">
          <TarjetaVia letra="A" titulo="Tal cual" v={o.desglose.A} elegida={elegida === 'A'} />
          <TarjetaVia letra="B" titulo="Con arreglo" v={o.desglose.B} elegida={elegida === 'B'} arreglo={arreglos.datos?.find((a) => a.id === (o.desglose.B?.arreglo_id ?? o.arreglo_id))} />
        </div>
      </section>

      {mercado && (
        <section className="seccion">
          <div className="fila separa" style={{ marginBottom: 10 }}>
            <h2>Mercado</h2>
            {anuncio?.ficha_id ? (
              <Link to={`/mercado/${anuncio.ficha_id}`} className="boton peq plano">Ver ficha</Link>
            ) : null}
          </div>
          <BloqueMercado m={mercado} compra={num(o.precio_compra)} />
        </section>
      )}

      <section className="seccion rejilla dos">
        <div className="bloque">
          <h3 style={{ marginBottom: 10 }}>Negociador</h3>
          <dl className="cuenta">
            <div><dt>Empieza ofreciendo</dt><dd>{euros(sugerida)}</dd></div>
            {ofertas.escalera?.length > 2 && (
              <div><dt>Escalera</dt><dd>{ofertas.escalera.map((x) => euros(x)).join(' → ')}</dd></div>
            )}
            <div><dt>No pagues más de</dt><dd>{euros(ofertas.maximo)}</dd></div>
            <div><dt>Piden ahora</dt><dd>{euros(o.precio_compra)}</dd></div>
            {num(anuncio?.precio_inicial) !== null && num(anuncio?.precio_inicial) !== num(o.precio_compra) && (
              <div><dt>Pedían al principio</dt><dd>{euros(anuncio?.precio_inicial)}</dd></div>
            )}
          </dl>
        </div>
        <div className="bloque">
          <h3 style={{ marginBottom: 10 }}>El anuncio</h3>
          {anuncio?.descripcion ? <p className="secundario pequeno" style={{ whiteSpace: 'pre-wrap' }}>{anuncio.descripcion}</p> : <p className="tenue pequeno">Sin descripción.</p>}
          <div className="fila mini tenue" style={{ marginTop: 10, gap: 12 }}>
            {num(anuncio?.vistas) !== null && <span>{num(anuncio?.vistas)} vistas</span>}
            {num(anuncio?.favoritos) !== null && <span>{num(anuncio?.favoritos)} favoritos</span>}
            {num(anuncio?.conversaciones) !== null && <span>{num(anuncio?.conversaciones)} chats</span>}
          </div>
          {!!anuncio?.problemas?.length && (
            <div className="fila" style={{ marginTop: 8, gap: 4 }}>
              {anuncio.problemas.map((p) => <span key={p} className="chip mala">{p.replace(/_/g, ' ')}</span>)}
            </div>
          )}
        </div>
      </section>

      {o.ficha_id ? (
        <section className="seccion">
          <h2>Ventas y anuncios en que se basa</h2>
          <ListaBase fichaId={o.ficha_id} grado={o.grado} />
        </section>
      ) : null}

      <div className="acciones">
        <button className="boton ofertar grande doble" disabled={!!enviando || decidida} onClick={() => setHoja('ofertar')}>
          Ofertar {euros(sugerida)}
        </button>
        <button className="boton primario grande" disabled={!!enviando || decidida} onClick={() => setHoja('comprar')} title={confBaja ? 'Pocos comparables: no se recomienda' : undefined}>
          Comprar {euros(precioCompra)}
        </button>
        <button className="boton grande" disabled={!!enviando || decidida} onClick={() => accionar('negociar')}>
          {enviando === 'negociar' ? <span className="girando" /> : ''} Negociar
        </button>
        <button className="boton peligro grande" disabled={!!enviando || o.estado === 'descartada'} onClick={() => setHoja('descartar')} aria-label="Descartar">
          <span className="texto-ancho"> Descartar</span>
        </button>
      </div>

      <HojaOfertar
        anuncioId={id}
        ofertas={ofertas}
        abierta={hoja === 'ofertar'}
        cerrar={() => setHoja(null)}
        alHecho={(r) => {
          setHoja(null);
          tostada('Oferta preparada: revisa el mensaje antes de aprobarlo.');
          if (r.negociacion_id) navegar(`/negociaciones/${r.negociacion_id}`);
          else void d.recargar();
        }}
      />
      <HojaComprar
        anuncioId={id}
        precioDefecto={precioCompra}
        acordado={num(o.precio_acordado) !== null}
        maximo={num(ofertas.maximo)}
        confBaja={confBaja}
        abierta={hoja === 'comprar'}
        cerrar={() => setHoja(null)}
        alHecho={() => {
          setHoja(null);
          tostada('Comprado: en el stock como «en camino» y con su envío creado.');
          void d.recargar();
        }}
      />
      <Hoja titulo="Descartar" abierta={hoja === 'descartar'} cerrar={() => setHoja(null)}>
        <p className="secundario">Deja de salir en la lista de chollos.</p>
        <div className="fila" style={{ marginTop: 16 }}>
          <button className="boton primario" disabled={!!enviando} onClick={() => accionar('descartar')}>Descartar</button>
          <button className="boton plano" onClick={() => setHoja(null)}>Cancelar</button>
        </div>
      </Hoja>
    </div>
  );
}

function Volver() {
  const navegar = useNavigate();
  return (
    <a
      className="volver"
      href="#/oportunidades"
      onClick={(e) => {
        if (window.history.length > 1) {
          e.preventDefault();
          navegar(-1);
        }
      }}
    >
      <IcAtras tam={18} /> Chollos
    </a>
  );
}

const FILAS: [keyof Via_Desglose, string, 1 | -1][] = [
  ['precio_venta', 'Precio de venta', 1],
  ['compra', 'Compra', -1],
  ['envio_compra', 'Envío de compra', -1],
  ['envio_venta', 'Envío de venta', -1],
  ['comision', 'Comisión', -1],
  ['material', 'Material (embalaje, limpieza)', -1],
  ['pieza', 'Pieza', -1],
  ['coste_horas', 'Tu tiempo', -1],
  ['riesgo', 'Riesgo de que el arreglo falle', -1],
  ['iva_rebu', 'IVA REBU', -1],
  ['perdidas', 'Margen para imprevistos', -1],
];

function TarjetaVia({ letra, titulo, v, elegida, arreglo }: { letra: 'A' | 'B'; titulo: string; v: Via_Desglose | null | undefined; elegida: boolean; arreglo?: Arreglo }) {
  if (!v) {
    return (
      <div className="via">
        <div className="via-cabeza"><h3>{titulo}</h3></div>
        <p className="tenue pequeno">{letra === 'B' ? 'No hay ningún arreglo barato que sirva para este anuncio.' : 'Sin cálculo.'}</p>
      </div>
    );
  }
  return (
    <div className={`via${elegida ? ' elegida' : ''}`}>
      <div className="via-cabeza">
        <h3>{titulo}</h3>
        {elegida && <span className="chip buena">Recomendada</span>}
      </div>
      {letra === 'B' && v.arreglo_id && (
        <p className="pequeno secundario" style={{ marginBottom: 8 }}>
          Arreglo: <b>{arreglo?.nombre ?? String(v.arreglo_id).replace(/_/g, ' ')}</b>
          {num(v.exito) !== null && `, sale bien el ${pct(v.exito)} de las veces`}
          {arreglo && !arreglo.se_hacer && <span className="pierde">. Lo tienes marcado como que no sabes hacerlo.</span>}
        </p>
      )}
      <dl className="cuenta">
        {FILAS.map(([k, t, signo]) => {
          const n = num(v[k] as never);
          if (n === null) return null;
          const extra = k === 'coste_horas' && num(v.horas) !== null ? <small>{n1(v.horas)} h</small> : null;
          return (
            <div key={k} className={n === 0 ? 'cero' : ''}>
              <dt>{t}{extra}</dt>
              <dd>{signo > 0 ? euros(n) : n === 0 ? '0 €' : `−${euros(n, !Number.isInteger(n))}`}</dd>
            </div>
          );
        })}
        <div className="total">
          <dt>Beneficio</dt>
          <dd className={(num(v.beneficio) ?? 0) >= 0 ? 'gana' : 'pierde'}>{eurosSigno(v.beneficio)}</dd>
        </div>
      </dl>
      <div className="fila pequeno secundario" style={{ marginTop: 10, gap: 14 }}>
        <span>{pct(v.rentabilidad)} rentable</span>
        <span>~{dias(v.dias_venta)}</span>
        <span>{pct(v.prob_14d)} en 14 días</span>
      </div>
    </div>
  );
}

export function BloqueMercado({ m, compra }: { m: Estimacion; compra?: number | null }) {
  const precio = num(m.precio);
  const bajo = num(m.rango?.[0]) ?? num(m.rapido);
  const alto = num(m.rango?.[1]) ?? num(m.maximo);
  const marcas = [precio, bajo, alto, compra ?? null].filter((x): x is number => x !== null);
  const min = Math.min(...marcas) * 0.9;
  const max = Math.max(...marcas) * 1.06;
  const pos = (x: number) => `${((x - min) / (max - min)) * 100}%`;
  const tend = num(m.tendencia);
  return (
    <div className="bloque">
      {m.fuente === 'manual' && m.manual && (
        <div className="aviso-ojo" style={{ marginBottom: 10 }}>
          Precio puesto por ti ({euros(m.manual.precio)}){m.manual.hasta ? `, manda hasta el ${fecha(m.manual.hasta)}` : ''}.
          {num(m.manual.precio_calculado) !== null ? ` El cálculo decía ${euros(m.manual.precio_calculado)}.` : ''}
        </div>
      )}
      {precio !== null && bajo !== null && alto !== null && (
        <div className="medidor" aria-hidden="true">
          <div className="tramo" style={{ left: pos(bajo), width: `calc(${pos(alto)} - ${pos(bajo)})` }} />
          {compra != null && (
            <div className="marca-m compra" style={{ left: pos(compra) }}>
              <b>{euros(compra)}</b>
              <i>piden</i>
            </div>
          )}
          <div className="marca-m" style={{ left: pos(precio) }}>
            <b>{euros(precio)}</b>
            <i>realista</i>
          </div>
        </div>
      )}
      <div className="datos-mercado">
        <div className="dato"><div className="v">{euros(m.precio)}</div><div className="r">precio realista</div></div>
        <div className="dato"><div className="v">{bajo !== null ? `${euros(bajo)}–${euros(alto)}` : '—'}</div><div className="r">rango normal</div></div>
        <div className="dato" title={notaVentas(m) ?? undefined}><div className="v">{ventasMes(m)}</div><div className="r">ventas al mes{notaVentas(m) ? <><br /><span className="mini tenue">{notaVentas(m)}</span></> : null}</div></div>
        <div className="dato"><div className="v">{dias(m.dias_mediana)}</div><div className="r">tarda en venderse</div></div>
        <div className="dato"><div className="v">{euros(m.rapido)}</div><div className="r">para vender en ~3 días</div></div>
        <div className="dato"><div className="v">{euros(m.maximo)}</div><div className="r">si esperas 3+ semanas</div></div>
        <div className="dato">
          <div className={`v ${tend !== null && tend < 0 ? 'pierde' : tend !== null && tend > 0 ? 'gana' : ''}`}>{pctSigno(m.tendencia)}</div>
          <div className="r">tendencia del mes</div>
        </div>
        <div className="dato"><div className="v">{num(m.n_comparables) ?? 0}</div><div className="r">ventas comparables ({m.confianza ?? 'sin datos'})</div></div>
      </div>
      {m.curva && m.curva.length > 0 && (
        <details style={{ marginTop: 14 }}>
          <summary className="pequeno secundario" style={{ cursor: 'pointer' }}>Precio frente a tiempo de venta</summary>
          <table className="tabla" style={{ marginTop: 8 }}>
            <thead><tr><th>Si lo pones a</th><th className="num">Tarda</th><th className="num">Se vende en 14 días</th></tr></thead>
            <tbody>
              {m.curva.map((c, i) => (
                <tr key={i}><td className="cifra">{euros(c.precio)}</td><td className="num">{dias(c.dias)}</td><td className="num">{pct(c.p14)}</td></tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}

export function FilaAnuncio({ a, nicho }: { a: AnuncioCorto; nicho?: string | null }) {
  const contenido = (
    <>
      <Foto src={a.foto} nicho={nicho} alt={a.titulo} tam={44} />
      <div style={{ minWidth: 0 }}>
        <div className="t">{a.titulo}</div>
        <div className="fila mini secundario" style={{ gap: 6 }}>
          <SelloGrado grado={a.grado} />
          <span>{a.ciudad ?? ''}</span>
          <span className={a.estado === 'vendido' ? 'gana' : ''}>{a.estado}</span>
          <span className="tenue">{haceCuanto(a.publicado_en)}</span>
        </div>
      </div>
      <b className="cifra">{euros(a.precio)}</b>
    </>
  );
  return a.url ? (
    <a href={a.url} target="_blank" rel="noreferrer">{contenido}</a>
  ) : (
    <div>{contenido}</div>
  );
}

