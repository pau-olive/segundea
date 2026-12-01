import { useEffect, useState } from 'react';
import { api } from '../api/cliente';
import type { ArticuloVenta } from '../api/tipos';
import { CajaError, Cabecera, Cargando, Hoja, Vacio, textoError, useTostada } from '../componentes/Comunes';
import { Foto } from '../componentes/Foto';
import { IcExterno } from '../componentes/Iconos';
import { Etiqueta, SelloGrado } from '../componentes/Piezas';
import { dias, euros, num } from '../util/formato';
import { useDatos } from '../util/useDatos';

const PLATAFORMAS = [
  ['wallapop', 'Wallapop'],
  ['vinted', 'Vinted'],
  ['ebay', 'eBay'],
  ['milanuncios', 'Milanuncios'],
  ['otra', 'Otra'],
] as const;

type Hojas = { tipo: 'publicar' | 'precio' | 'vendido'; a: ArticuloVenta } | null;

export function Venta() {
  const tostada = useTostada();
  const d = useDatos(() => api.venta(), []);
  const [vista, setVista] = useState<'todo' | 'fotos' | 'publicado'>('todo');
  const [hoja, setHoja] = useState<Hojas>(null);
  const [ocupado, setOcupado] = useState<number | null>(null);
  const items = d.datos?.items ?? [];
  const visibles = items
    .filter((a) => vista === 'todo' || a.estado === vista)
    .sort((x, y) => Number(y.recomendacion?.accion === 'bajar') - Number(x.recomendacion?.accion === 'bajar') || (num(y.dias_publicado) ?? -1) - (num(x.dias_publicado) ?? -1));
  const listos = items.filter((a) => a.estado === 'fotos').length;
  const publicados = items.filter((a) => a.estado === 'publicado').length;
  const valor = items.reduce((t, a) => t + (num(a.precio_publicado) ?? num(a.precio_sugerido) ?? 0), 0);

  async function hacer(sid: number, fn: () => Promise<unknown>, ok: string) {
    setOcupado(sid);
    try {
      await fn();
      tostada(ok);
      setHoja(null);
      await d.recargar();
      return true;
    } catch (e) {
      tostada(textoError(e), true);
      return false;
    } finally {
      setOcupado(null);
    }
  }

  return (
    <div className="pagina">
      <Cabecera titulo="A la venta" sub={d.datos ? `${items.length} artículos, unos ${euros(valor)} a precio de venta` : 'Cargando…'} />
      <div className="segmentos" role="group" aria-label="Filtrar" style={{ marginBottom: 12 }}>
        <button aria-pressed={vista === 'todo'} onClick={() => setVista('todo')}>Todo<span className="n">{items.length}</span></button>
        <button aria-pressed={vista === 'fotos'} onClick={() => setVista('fotos')}>Listos para publicar<span className="n">{listos}</span></button>
        <button aria-pressed={vista === 'publicado'} onClick={() => setVista('publicado')}>Publicados<span className="n">{publicados}</span></button>
      </div>

      {d.error && <CajaError error={d.error} reintentar={d.recargar} />}
      {!d.datos && !d.error && <Cargando alto={180} filas={3} />}
      {d.datos && visibles.length === 0 && (
        <Vacio titulo="Nada a la venta">
          <span>Cuando un artículo del stock pasa a «Fotos» aparece aquí listo para publicar.</span>
        </Vacio>
      )}

      <div className="lista-ops">
        {visibles.map((a) => {
          const publicado = a.estado === 'publicado';
          const rec = a.recomendacion;
          const precio = num(a.precio_publicado);
          const sug = num(a.precio_sugerido);
          return (
            <article key={a.id} className="bloque pila" style={{ gap: 10, margin: 0 }}>
              <div className="fila" style={{ flexWrap: 'nowrap', alignItems: 'flex-start', gap: 12 }}>
                <Foto src={a.foto ?? a.fotos?.[0]} alt={a.titulo} tam={64} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="fila" style={{ gap: 6, flexWrap: 'nowrap', alignItems: 'flex-start' }}>
                    <SelloGrado grado={a.grado} />
                    <b className="op-titulo">{a.titulo}</b>
                  </div>
                  <div className="fila mini secundario" style={{ marginTop: 4, gap: 10 }}>
                    <span className={`chip ${publicado ? 'buena' : 'ojo'}`}>{publicado ? `Publicado hace ${dias(a.dias_publicado)}` : 'Listo para publicar'}</span>
                    {(a.plataformas ?? []).map((p, i) =>
                      p.url ? (
                        <a key={i} href={p.url} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                          {p.plataforma} <IcExterno tam={12} />
                        </a>
                      ) : (
                        <span key={i}>{p.plataforma}</span>
                      ),
                    )}
                  </div>
                </div>
                <Etiqueta beneficio={a.beneficio_si_vende} />
              </div>

              <div className="precios-venta">
                <div>
                  <b className={precio !== null && sug !== null && precio > sug * 1.15 ? 'pierde' : ''}>{precio !== null ? euros(precio) : '—'}</b>
                  <small>publicado</small>
                </div>
                <div><b>{euros(a.precio_sugerido)}</b><small>sugerido</small></div>
                <div><b>{euros(a.precio_rapido)}</b><small>rápido (~3 días)</small></div>
              </div>

              {publicado && (
                <div className="fila pequeno secundario" style={{ gap: 14 }}>
                  <span><b className="cifra">{num(a.vistas) ?? 0}</b> vistas</span>
                  <span><b className="cifra">{num(a.favoritos) ?? 0}</b> favoritos</span>
                  <span><b className="cifra">{num(a.conversaciones) ?? 0}</b> chats</span>
                  {!!a.bajadas?.length && <span className="tenue">{a.bajadas.length} {a.bajadas.length === 1 ? 'bajada' : 'bajadas'}</span>}
                </div>
              )}
              {num(a.precio_minimo) !== null && (
                <div className={`pequeno ${precio !== null && precio < (num(a.precio_minimo) ?? 0) ? 'pierde' : 'secundario'}`}>
                  {precio !== null && precio < (num(a.precio_minimo) ?? 0) ? 'Está por debajo del mínimo: ' : 'No bajes de '}
                  <b className="cifra">{euros(a.precio_minimo)}</b>
                  {num(a.coste_total) !== null ? ` (te costó ${euros(a.coste_total)})` : ''}.
                </div>
              )}

              {rec && rec.accion !== 'mantener' && (
                <div className="recomendacion">
                  <span>
                    <b>{rec.accion === 'bajar' ? `Bájalo a ${euros(rec.precio)}` : `Puedes subirlo a ${euros(rec.precio)}`}.</b> {rec.motivo}
                  </span>
                  <button
                    className="boton peq"
                    style={{ justifySelf: 'start' }}
                    disabled={ocupado === a.id}
                    onClick={() => hacer(a.id, () => api.cambiarPrecio(a.id, num(rec.precio)!), `Precio cambiado a ${euros(rec.precio)}`)}
                  >
                    {ocupado === a.id && <span className="girando" />} {rec.accion === 'bajar' ? 'Bajar' : 'Subir'} a {euros(rec.precio)}
                  </button>
                </div>
              )}
              {rec && rec.accion === 'mantener' && <div className="recomendacion mantener">{rec.motivo}</div>}

              <div className="fila">
                {!publicado ? (
                  <button className="boton primario" onClick={() => setHoja({ tipo: 'publicar', a })}>Publicar</button>
                ) : (
                  <>
                    <button className="boton primario" onClick={() => setHoja({ tipo: 'vendido', a })}>Vendido</button>
                    <button className="boton" onClick={() => setHoja({ tipo: 'precio', a })}>Cambiar precio</button>
                  </>
                )}
              </div>
            </article>
          );
        })}
      </div>

      <Hoja titulo="Publicar" abierta={hoja?.tipo === 'publicar'} cerrar={() => setHoja(null)}>
        {hoja?.tipo === 'publicar' && <FormPublicar a={hoja.a} ocupado={ocupado === hoja.a.id} enviar={(x) => hacer(hoja.a.id, () => api.publicar(hoja.a.id, x), 'Publicado')} />}
      </Hoja>
      <Hoja titulo="Cambiar precio" abierta={hoja?.tipo === 'precio'} cerrar={() => setHoja(null)}>
        {hoja?.tipo === 'precio' && <FormPrecioVenta a={hoja.a} ocupado={ocupado === hoja.a.id} enviar={(p) => hacer(hoja.a.id, () => api.cambiarPrecio(hoja.a.id, p), `Precio cambiado a ${euros(p)}`)} />}
      </Hoja>
      <Hoja titulo="Vendido" abierta={hoja?.tipo === 'vendido'} cerrar={() => setHoja(null)}>
        {hoja?.tipo === 'vendido' && <FormVendido a={hoja.a} ocupado={ocupado === hoja.a.id} enviar={(x) => hacer(hoja.a.id, () => api.vendido(hoja.a.id, x), x.en_mano ? 'Vendido en mano' : 'Vendido: tienes un envío pendiente en «Envíos»')} />}
      </Hoja>
    </div>
  );
}

const aNum = (v: string) => (v.trim() === '' ? null : Number(v.replace(',', '.')));
const ok = (n: number | null) => n !== null && Number.isFinite(n) && n >= 0;

function CampoE({ etiqueta, valor, poner, grande }: { etiqueta: string; valor: string; poner: (v: string) => void; grande?: boolean }) {
  return (
    <label className="campo">
      <span>{etiqueta}</span>
      <div className="entrada-con-unidad">
        <input className="entrada cifra" style={grande ? { fontSize: '1.4rem', minHeight: 52 } : undefined} inputMode="decimal" value={valor} onChange={(e) => poner(e.target.value)} />
        <em>€</em>
      </div>
    </label>
  );
}

function Atajos({ a, poner }: { a: ArticuloVenta; poner: (v: string) => void }) {
  const xs: [string, number | null][] = [
    ['sugerido', num(a.precio_sugerido)],
    ['rápido', num(a.precio_rapido)],
    ...(a.recomendacion && a.recomendacion.accion !== 'mantener' ? ([['recomendado', num(a.recomendacion.precio)]] as [string, number | null][]) : []),
  ];
  return (
    <div className="escalera">
      {xs.filter(([, v]) => v !== null).map(([t, v]) => (
        <button type="button" key={t} onClick={() => poner(String(v))}>
          <b className="cifra">{euros(v)}</b>
          <small>{t}</small>
        </button>
      ))}
    </div>
  );
}

function FormPublicar({ a, ocupado, enviar }: { a: ArticuloVenta; ocupado: boolean; enviar: (x: { precio: number; plataforma: string; url?: string }) => void }) {
  const [precio, setPrecio] = useState(String(num(a.precio_sugerido) ?? ''));
  const [plataforma, setPlataforma] = useState('wallapop');
  const [url, setUrl] = useState('');
  const n = aNum(precio);
  return (
    <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); if (ok(n) && n! > 0) enviar({ precio: n!, plataforma, ...(url.trim() ? { url: url.trim() } : {}) }); }}>
      <CampoE etiqueta="Precio" valor={precio} poner={setPrecio} grande />
      <Atajos a={a} poner={setPrecio} />
      <label className="campo">
        <span>Dónde</span>
        <select className="entrada" value={plataforma} onChange={(e) => setPlataforma(e.target.value)}>
          {PLATAFORMAS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
        </select>
      </label>
      <label className="campo">
        <span>Enlace del anuncio (opcional)</span>
        <input className="entrada" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://es.wallapop.com/item/…" />
        <small>Si es de Wallapop, el radar sigue tu anuncio y verás sus vistas, favoritos y chats.</small>
      </label>
      <button className="boton primario grande" disabled={!ok(n) || !n || ocupado}>{ocupado && <span className="girando" />} Publicar a {ok(n) ? euros(n) : '—'}</button>
    </form>
  );
}

function FormPrecioVenta({ a, ocupado, enviar }: { a: ArticuloVenta; ocupado: boolean; enviar: (p: number) => void }) {
  const [precio, setPrecio] = useState(String(num(a.recomendacion?.precio) ?? num(a.precio_publicado) ?? ''));
  const n = aNum(precio);
  return (
    <form className="pila" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); if (ok(n) && n! > 0) enviar(n!); }}>
      <p className="secundario">Ahora está a <b className="cifra">{euros(a.precio_publicado)}</b>. Cámbialo también en {a.plataformas?.[0]?.plataforma ?? 'la plataforma'}.</p>
      <CampoE etiqueta="Precio nuevo" valor={precio} poner={setPrecio} grande />
      <Atajos a={a} poner={setPrecio} />
      <button className="boton primario grande" disabled={!ok(n) || !n || ocupado}>{ocupado && <span className="girando" />} Cambiar a {ok(n) ? euros(n) : '—'}</button>
    </form>
  );
}

function FormVendido({ a, ocupado, enviar }: { a: ArticuloVenta; ocupado: boolean; enviar: (x: { precio: number; comision?: number; envio?: number; en_mano?: boolean }) => void }) {
  const [precio, setPrecio] = useState(String(num(a.precio_publicado) ?? ''));
  const [comision, setComision] = useState('0');
  const [envio, setEnvio] = useState('0');
  const [mano, setMano] = useState(false);
  useEffect(() => {
    if (mano) setEnvio('0');
  }, [mano]);
  const n = aNum(precio);
  const c = aNum(comision) ?? 0;
  const e = aNum(envio) ?? 0;
  const valido = ok(n) && !!n && ok(c) && ok(e);
  return (
    <form className="pila" style={{ gap: 14 }} onSubmit={(ev) => { ev.preventDefault(); if (valido) enviar({ precio: n!, comision: c, envio: e, en_mano: mano }); }}>
      <CampoE etiqueta="Precio de venta" valor={precio} poner={setPrecio} grande />
      <div className="rejilla dos">
        <CampoE etiqueta="Comisión" valor={comision} poner={setComision} />
        {!mano && <CampoE etiqueta="Envío que pagas tú" valor={envio} poner={setEnvio} />}
      </div>
      <label className="casilla">
        <input type="checkbox" checked={mano} onChange={(ev) => setMano(ev.target.checked)} />
        <span>Entregado en mano (no hay envío que hacer)</span>
      </label>
      {!mano && <p className="tenue pequeno">Se crea un envío en «Mando yo» con 3 días hábiles de plazo.</p>}
      <button className="boton primario grande" disabled={!valido || ocupado}>{ocupado && <span className="girando" />} Marcar vendido</button>
    </form>
  );
}
