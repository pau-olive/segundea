# Segundea: contrato entre piezas

Radar del mercado de segunda mano (Wallapop primero), precio real por producto
y estado, ventas estimadas, oportunidades ordenadas por rentabilidad, negociación y compra **siempre con
el visto bueno del usuario**. Todo en español (código, comentarios, textos de la interfaz). Hora de España (Europe/Madrid).

**Reglas de negocio fijas**
- Nada muy roto: fuera "no enciende", "para piezas", pantallas rotas, iCloud/cuenta bloqueada, mojado, "sin probar".
- Arreglos solo baratos: ≤ `ajustes.arreglo_max_coste` € (15) y ≤ `arreglo_max_min` min (30), sin soldar, y solo los `arreglos.se_hacer = true` (si ninguno lo está, la vía B se calcula igual pero se marca "arreglo que no sabes hacer").
- Nunca se compra ni se envía un mensaje sin el visto bueno del usuario mientras `ajustes.negociador_modo = 'borrador'` / `compra_auto = false`.
- Precio conservador: el de venta para decidir es entre p40 y mediana de ventas, no lo que se pide.
- Confianza baja (< 5 comparables) ⇒ nunca se recomienda comprar.
- IA de pago (Haiku/Opus) solo si `ajustes.ia_activa = true` y hay `ANTHROPIC_API_KEY`; todo debe funcionar sin ella (reglas).

## Estructura

```
db/schema.sql            esquema (fuente de verdad) · db/migraciones/NNN_x.sql para cambios
segundea/config.py db.py limitador.py salud.py migrar.py __main__.py   base común
segundea/radar/          Wallapop: buscar, detalle, seguimiento, republicados
segundea/normalizar/     anuncio → ficha + grado + extras + problemas
segundea/mercado/        ventas detectadas, precios por ficha/grado, curva, confianza
segundea/externos/       eBay vendidos, Back Market
segundea/oportunidades/  vías A/B, costes, riesgo, nota, apertura/máximo, simulador
segundea/tareas.py       cola de botones (actualizar/tasar/recalcular)
segundea/motor.py        bucle que encadena normalizar → mercado → oportunidades
segundea/avisos/         Telegram/ntfy/push + vigilante + resumen diario
segundea/negociador/     estrategia y mensajes (modo borrador)
segundea/asistente/      chat con Opus + herramientas (router FastAPI)
segundea/api/            FastAPI: endpoints, auth, sirve web/dist
web/                     React + Vite (build → web/dist)
```

Cada módulo de proceso largo expone `main(args)` (lo llama `python -m segundea <comando>`), hace
`salud.latido("<componente>")` en cada vuelta buena, `salud.fallo(...)` en errores, y **nunca muere** por
un error puntual (captura, registra, espera y sigue). Toda petición a Wallapop pasa por
`limitador.esperar_turno("wallapop")`; ante 403/429/captcha → `limitador.frenar("wallapop", 30, motivo)`.

## Funciones públicas entre módulos (firmas fijas)

```python
# segundea.radar
buscar(keywords: str, nicho: str | None = None, paginas: int = 1, busqueda_id: int | None = None) -> list[str]   # ids de anuncio guardados/actualizados
revisar(anuncio_ids: list[str]) -> dict          # vuelve a mirar esos anuncios (precio, reservado, 404→desaparecido); {"revisados":n,"cambios":m}
detalle(anuncio_id: str) -> dict | None          # baja y guarda el detalle (condición, contadores, atributos)

# segundea.normalizar
normalizar_pendientes(limite: int = 500) -> int  # anuncios con normalizado_en NULL (o re-normalizar si cambian)
normalizar_anuncio(anuncio_id: str) -> dict      # escribe ficha_id, grado, extras, problemas, arreglable, conf_norm
identificar(texto: str, nicho: str | None = None) -> dict
    # {"ficha_id": int|None, "clave": str|None, "nombre": str|None, "nicho": str|None,
    #  "grado": "A".."D"|None, "extras": {}, "problemas": [], "conf": float}

# segundea.mercado
detectar_ventas() -> int                         # anuncios terminados → tabla ventas (pesos), idempotente
recalcular(ficha_id: int | None = None) -> int   # escribe precios (hoy) de esa ficha o de todas; devuelve nº filas
estimar(ficha_id: int, grado: str, extras: dict | None = None) -> dict
    # {"precio": 315, "rango": [290, 345], "rapido": 290, "maximo": 345, "confianza": "alta",
    #  "n_comparables": 22, "ventas_mes": 21.4, "dias_mediana": 6, "tendencia": -0.02,
    #  "curva": [...], "ajustes_aplicados": {...}, "comparables": ["wallapop:..", ...]}

# segundea.oportunidades
puntuar_pendientes() -> int                      # anuncios activos normalizados sin oportunidad o con datos nuevos
puntuar(anuncio_id: str) -> dict | None          # escribe/actualiza oportunidades; None si no es candidata
simular(precio_compra: float, ficha_id: int, grado: str, extras: dict | None = None,
        arreglo_id: str | None = None, nicho: str | None = None) -> dict   # mismo desglose que oportunidades.desglose

# segundea.externos
actualizar_externos(ficha_id: int | None = None) -> int

# segundea.negociador
preparar(anuncio_id: str) -> int                 # crea negociación (estado 'preparada') con apertura/máximo y 1.er mensaje en borrador
siguiente_mensaje(negociacion_id: int, texto_vendedor: str | None = None) -> dict   # {"texto":..,"estado":..,"precio":..,"pasar_a_humano":bool}

# segundea.avisos
enviar_pendientes() -> int

# segundea.acciones   (lo usan la API, los botones de Telegram/ntfy y el asistente)
aplicar_accion(anuncio_id: str, accion: str, precio: float | None = None, origen: str = "web") -> dict
    # accion: 'comprar' | 'negociar' | 'ofertar' | 'descartar' | 'vista'
    # comprar  → oportunidad 'aprobada' + fila en stock ('en_camino', precio pagado = precio o el pedido)
    # negociar/ofertar → oportunidad 'negociando' + negociador.preparar() (ofertar fija la apertura a `precio`)
    # devuelve {"ok":True,"estado":..,"negociacion_id":n|None,"stock_id":n|None}; respeta tope_articulo y gasto_max_dia

# segundea.tareas
crear_tarea(tipo: str, params: dict) -> int      # aplica límite_botones_hora y enfriamiento (misma ficha/nicho < 5 min ⇒ devuelve la tarea existente)
class LimiteSuperado(Exception): reintentar_en_seg: int
```


## Desglose de una oportunidad (`oportunidades.desglose`, `simular()`)

```json
{"A": {"precio_venta": 205, "compra": 190, "envio_compra": 7, "envio_venta": 0, "comision": 0,
       "material": 1.5, "pieza": 0, "horas": 0.5, "coste_horas": 6, "riesgo": 0, "iva_rebu": 2.6,
       "perdidas": 1.2, "beneficio": 4, "rentabilidad": 0.02, "dias_venta": 6, "prob_14d": 0.8},
 "B": {..., "arreglo_id": "joystick_drift", "pieza": 8, "horas": 0.5, "exito": 0.9, "riesgo": 5, "beneficio": 48},
 "elegida": "B", "precio_ref": {...salida de mercado.estimar...}}
```
`iva_rebu` = 21/121 del margen positivo (precio_venta − compra) si `ajustes.iva_rebu`. `perdidas` = `perdidas_pct` × margen.
`riesgo` (vía B) = (1 − exito) × (compra + pieza − valor_recuperable_sin_arreglar).

## API HTTP (FastAPI, puerto 8740, prefijo /api)

Auth: cabecera `Authorization: Bearer <SEGUNDEA_TOKEN>` en todo salvo `GET /api/salud`.
Errores: `{"error": "texto en español"}` con código HTTP adecuado. Fechas ISO-8601 con zona.

| Método y ruta | Qué devuelve |
|---|---|
| `GET /api/salud` | `{"ok":bool,"componentes":[{"componente","ultimo_ok","ultimo_error","error","retraso_seg"}],"actualizado_hace_seg":n}` |
| `GET /api/resumen` | `{"mes":{"beneficio":..,"vendidos":..,"invertido":..},"capital":{"en_stock":..,"disponible":..},"hoy":{"oportunidades":n,"nuevas":n,"anuncios_nuevos":n},"negociaciones_activas":n,"avisos_sin_leer":n,"ultima_actualizacion":ts}` |
| `GET /api/oportunidades` | query: `nicho, via (A/B/todas), min_beneficio, min_rentabilidad, max_precio, riesgo (bajo/medio/alto, coma), envio (true/false), mano (true: dentro de radio_km_mano), estado (por defecto nueva,vista), orden (nota/beneficio/rentabilidad/dias/recientes), limit (50), offset` → `{"total":n,"items":[Oportunidad]}` |
| `GET /api/oportunidades/{anuncio_id}` | `Oportunidad` + `"anuncio":Anuncio` + `"mercado":estimar()` + `"comparables":[Anuncio corto]` |
| `POST /api/oportunidades/{anuncio_id}/accion` | body `{"accion":"comprar"|"negociar"|"ofertar"|"descartar","precio":num?}` → `{"ok":true,"estado":..,"negociacion_id":n?}` (comprar = 'aprobada' + crea stock 'en_camino' con lo pagado; sin compra automática real) |
| `GET /api/mercado/fichas?q=&nicho=&limit=` | `{"items":[{"id","nombre","nicho","clave","grados":{"B":{"precio","ventas_mes","dias_mediana","confianza","activos"}}}]}` |
| `GET /api/mercado/fichas/{id}` | `{"ficha":{..},"grados":{"A":estimar(),..},"serie":[{"fecha","grado","mediana","ventas_mes","activos"}],"activos":[Anuncio corto]}` |
| `GET /api/mercado/fichas/{id}/ventas?grado=` | `{"items":[{"anuncio_id","titulo","precio","peso","motivo","dias","fecha","url","foto"}]}` |
| `POST /api/actualizar` | body `{"tipo":"ficha"|"nicho","id":ficha_id|"consolas"}` → `{"tarea_id":n}` ; 429 `{"error":..,"reintentar_en_seg":n}` si pasa del límite |
| `POST /api/tasar` | body `{"texto":"ps5 digital con 2 mandos","foto_base64":opcional}` → `{"tarea_id":n}` |
| `GET /api/tareas/{id}` | `{"id","tipo","estado","progreso","resultado","error"}` (resultado de tasar = identificar()+estimar()+simular() a un precio sugerido) |
| `GET /api/limites` | `{"botones":{"usados_hora":n,"limite_hora":n},"wallapop":{"tokens":..,"pausado_hasta":..}}` |
| `GET /api/negociaciones?estado=` | `{"items":[{"id","anuncio_id","titulo","foto","estado","modo","apertura","maximo","precio_actual","ultimo_mensaje","actualizada_en"}]}` |
| `GET /api/negociaciones/{id}` | negociación completa + anuncio |
| `POST /api/negociaciones/{id}/mensaje` | body `{"texto":"..","de":"pau"|"vendedor"}` → negociación (si `de=vendedor` el bot propone respuesta) |
| `POST /api/negociaciones/{id}/tomar` · `/aprobar_mensaje` · `/cancelar` | negociación |
| `GET /api/stock?estado=` · `POST /api/stock` · `PATCH /api/stock/{id}` | `{"items":[Stock]}` / Stock |
| `GET /api/cuentas?mes=2026-11` | `{"mes","vendidos","ingresos","costes","iva_rebu","beneficio","beneficio_estimado","acierto_pct","por_nicho":[..],"por_mes":[..]}` |
| `GET /api/ajustes` · `PUT /api/ajustes` | `{clave: valor}` |
| `GET /api/arreglos` · `PATCH /api/arreglos/{id}` | lista / arreglo (`se_hacer`, `activo`, costes) |
| `GET /api/avisos` · `POST /api/avisos/{id}/leido` | `{"items":[Aviso]}` |
| `POST /api/push/registrar` | body `{"token","plataforma"}` |
| `POST /api/asistente` | body `{"conversacion":uuid?,"mensaje":"..","foto_base64":opcional}` → **SSE** `text/event-stream`: eventos `{"tipo":"texto","delta":".."}`, `{"tipo":"herramienta","nombre":..}`, `{"tipo":"fin","conversacion":uuid}`, `{"tipo":"error","error":..}` |
| `GET /api/asistente/{conversacion}` | `{"mensajes":[{"rol","texto","creado_en"}]}` |

`Oportunidad` = fila de `oportunidades` + `titulo, foto, url, nicho, ficha_nombre, grado, ciudad, envio, publicado_en, distancia_km`.
`Anuncio corto` = `id, titulo, precio, foto, url, estado, grado, ciudad, publicado_en`.


## Ampliación 9/11: Ofertar · Comprar · A la venta · Envíos

**Ofertar (cantidad propia de cada anuncio).** `GET /api/oportunidades/{id}` añade
`"ofertas": {"sugerida": apertura, "escalera": [apertura, …, maximo], "maximo": maximo, "pedido": precio_compra}`
(escalera de 3-4 pasos decrecientes, como el negociador; si existe `segundea.negociador.estrategia`, se usa).
Botón **«Ofertar {sugerida} €»** con la cifra editable (no deja pasar del máximo sin confirmación expresa);
`POST /api/oportunidades/{id}/accion {"accion":"ofertar","precio":n}` (ya existe).
**Comprar**: `{"accion":"comprar","precio":n}` con el precio por defecto = acordado en la negociación o el pedido;
además de la fila de `stock` crea el **envío de entrada**.

**Tabla nueva `envios`** (migración `110_venta_envios.sql`):
`id, stock_id → stock, sentido ('entrada' compra que me llega | 'salida' venta que mando),
estado ('pendiente','preparando','enviado','en_transito','entregado','confirmado','incidencia','devuelto'),
transportista, seguimiento, coste, plazo_envio (timestamptz: hasta cuándo tengo que mandarlo), creado_en,
enviado_en, entregado_en, confirmado_en, notas`.
Y en `stock`: `plataformas jsonb default '[]'` ([{"plataforma":"wallapop","url":..,"item_id":..,"precio":..,"desde":..}]),
`precio_sugerido numeric`, `bajadas jsonb default '[]'`.

**A la venta** = stock en estado `fotos` (listo para publicar) o `publicado`.
| Método y ruta | Qué hace / devuelve |
|---|---|
| `GET /api/venta` | `{"items":[{stock…, "foto","dias_publicado","precio_publicado","precio_sugerido","precio_rapido","vistas","favoritos","conversaciones","recomendacion": {"accion":"mantener"|"bajar"|"subir","precio":n,"motivo":".."}|null, "beneficio_si_vende": n}]}`; sugerido/rápido de `mercado.estimar(ficha, grado, extras)`; recomendación «bajar» si lleva más días que la mediana de su ficha (o > 14 d) sin vender |
| `POST /api/stock/{id}/publicar` | body `{"precio":n,"plataforma":"wallapop","url":opcional}` → stock `publicado` + entrada en `plataformas`; si la url es de Wallapop, se guarda el item_id para que el radar siga **nuestro** anuncio (vistas/favoritos/chats) |
| `POST /api/stock/{id}/precio` | body `{"precio":n}` → cambia el precio publicado y apunta en `bajadas` |
| `POST /api/stock/{id}/vendido` | body `{"precio":n,"comision":n?,"envio":n?,"en_mano":bool?}` → stock `vendido` + venta propia (mercado) + **envío de salida** (`pendiente`, `plazo_envio` = +3 días hábiles) salvo `en_mano` |

**Envíos**
| Método y ruta | Qué hace / devuelve |
|---|---|
| `GET /api/envios?sentido=&estado=` | `{"items":[{envio…, "titulo","foto","stock_id","precio","contraparte_ciudad"}],"contadores":{"por_enviar":n,"en_camino_a_mi":n,"incidencias":n,"sin_confirmar":n}}` |
| `PATCH /api/envios/{id}` | estado, transportista, seguimiento, coste, notas (pone las fechas solas al cambiar de estado). Entrada `entregado` ⇒ stock `en_casa`; salida `confirmado` ⇒ dinero liberado |
| `GET /api/resumen` | añade `"envios": contadores` y `"a_la_venta": {"n":..,"valor":..}` |

Avisos nuevos (los genera `segundea.avisos`): plazo de envío a < 24 h sin enviar, salida entregada y sin confirmar a las 48 h,
entrada que lleva > 5 días sin llegar.

## Ampliación 9/11 (b): Contabilidad

Apartado propio «Contabilidad» (además de «Cuentas», que es el resumen de negocio). Orientativo: lo revisa el gestor.

**Tabla nueva `gastos`** (migración `120_contabilidad.sql`): `id, fecha date, concepto, categoria ('material','envios','herramientas','cuota_autonomo','gestoria','ia_software','transporte','otros'),
importe numeric (total pagado), iva_soportado numeric default 0, deducible boolean default true, stock_id → stock (opcional, si es de un artículo),
proveedor, justificante text (ruta del fichero), notas, creado_en`. Justificantes en `<SEGUNDEA_DATOS>/justificantes/AAAA/MM/` (la API los guarda y los sirve con token).
Y `stock.factura_compra`/`stock.factura_venta` text (ruta de justificante, opcional).

**Cálculos** (módulo `segundea/contabilidad/`):
- **Libro de ingresos y gastos**: cada venta (stock vendido) = ingreso; cada compra = gasto de existencias; más la tabla `gastos`.
- **IVA REBU** por operación (régimen especial de bienes usados, método operación a operación): margen = precio_venta − precio_compra (con los costes directos imputables del artículo); IVA = margen × 21/121 si margen > 0, si no 0. Por trimestre natural.
- **Modelo 303 (orientativo)**: IVA REBU devengado del trimestre − IVA soportado deducible de `gastos` (no de compras REBU).
- **Modelo 130 (orientativo)**: 20 % × (ingresos − gastos deducibles acumulados del año hasta el trimestre, sin IVA) − pagos de trimestres anteriores; nunca negativo.
- **DAC7**: por plataforma y año, nº de ventas y importe, con aviso al acercarse a 30 ventas o 2.000 €.
- Avisos (segundea.avisos): 10 días antes de fin de plazo trimestral (20 abr, 20 jul, 20 oct, 30 ene) y al llegar al 80 % de los umbrales DAC7.

| Método y ruta | Qué hace / devuelve |
|---|---|
| `GET /api/contabilidad/libro?desde=&hasta=&tipo=ingreso|gasto` | `{"items":[{"fecha","tipo","concepto","categoria","importe","iva","base","stock_id","gasto_id","justificante"}],"totales":{..}}` |
| `GET /api/contabilidad/trimestre?anio=&t=` | `{"anio","t","ingresos","compras","gastos","margen_rebu","iva_rebu","iva_soportado","m303":{"resultado"},"m130":{"rendimiento_acumulado","pago"},"operaciones":[..],"plazo":"2027-01-30"}` |
| `GET /api/contabilidad/anio?anio=` | 4 trimestres + total + DAC7 por plataforma |
| `GET/POST/PATCH/DELETE /api/contabilidad/gastos[/{id}]` | gastos (POST admite `justificante_base64` + `nombre_fichero`) |
| `GET /api/contabilidad/justificante/{ruta}` | el fichero |
| `GET /api/contabilidad/exportar?anio=&t=&formato=csv|xlsx` | descarga para el gestor (libro + resumen trimestral) |

## Ampliación 9/11 (c): márgenes por nicho y atención a compradores

**Márgenes por nicho** — ajuste nuevo `margenes` (migración `130_margenes.sql`), lo usan oportunidades, negociador y «a la venta»:
```json
{"consolas":       {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.25},
 "mandos":         {"neto_min": 12, "rent_min": 0.20, "rent_objetivo": 0.35, "solo_con_arreglo": true},
 "moviles":        {"neto_min": 35, "rent_min": 0.12, "rent_objetivo": 0.20},
 "tablets":        {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.22},
 "lego":           {"neto_min": 15, "rent_min": 0.20, "rent_objetivo": 0.35},
 "lego_precintado":{"neto_min": 25, "rent_min": 0.30, "rent_objetivo": 0.60},
 "_defecto":       {"neto_min": 30, "rent_min": 0.20, "rent_objetivo": 0.25}}
```
El «subnicho» (mandos, tablets, lego_precintado) sale de la ficha (modelo de mando, iPad, Lego grado A precintado).
`neto_min`/`rent_min` sustituyen a `beneficio_min`/`rentabilidad_min` globales (que quedan como último respaldo).
`rent_objetivo` = lo que el negociador intenta conseguir: la apertura apunta a comprar al precio que daría esa rentabilidad
(sin bajar del 15 % por debajo de lo pedido salvo anuncio viejo) y el máximo sigue siendo el de `neto_min`/`rent_min`.
En «a la venta», el **precio mínimo aceptable** de un artículo = el que deja `neto_min` sobre lo que costó (compra + envío + arreglo).

**Atención a compradores (`segundea/atencion/`)** — el bot contesta a TODOS los mensajes, también en nuestros anuncios:
- `responder(stock_id, conversacion_id, texto_comprador) -> dict` → `{"texto","accion":"responder"|"aceptar_oferta"|"contraofertar"|"humano","precio":n?}`
- Preguntas típicas con los datos del artículo (estado, extras, batería, qué incluye, envío por Wallapop, recogida, ¿sigue disponible?, ¿precio final?), regateo con suelo = precio mínimo aceptable (escalones hacia abajo, nunca por debajo), ofertas ridículas → respuesta educada con contraoferta, pagos fuera de Wallapop/WhatsApp/datos personales → nunca, se avisa a Pau.
- Mismo modo y topes que el negociador (`negociador_modo`: borrador/aprobado/auto, horario 9-22 h, ritmo humano), y nadie se queda sin respuesta: si el bot no sabe, pasa a `humano` y avisa a Pau.
- Tabla `conversaciones_venta` (migración `140_atencion.sql`): `id, stock_id, plataforma, conversacion_id, comprador, estado ('abierta','oferta','acordada','vendida','humano','cerrada'), precio_ofrecido, precio_acordado, mensajes jsonb, programado_para, creada_en, actualizada_en`.
- `canal_wallapop.leer_respuestas()` devuelve también los mensajes de chats de NUESTROS anuncios (item_id en `stock.plataformas`): esos van a `atencion.responder`, el resto al negociador.
- API: `GET /api/atencion` (lista), `GET /api/atencion/{id}`, `POST /api/atencion/{id}/mensaje|aprobar_mensaje|tomar|cerrar`; la web y la app los muestran en «Chats» con dos pestañas: **Compro** (negociaciones) y **Vendo** (atención).

## Ampliación 13/11: reputación del vendedor · anuncios que ya no existen

**Tabla `vendedores`** (migración `190_vendedores.sql`): `id, valoraciones, nota (0-5), vendidos, compras, publicados,
denuncias, tipo, top, registrado_en, raw, actualizado_en`. La rellena el radar (`radar/vendedores.py`, paso 3c del bucle,
≤ 5 por vuelta y solo con fichas de sobra) con `GET /users/{id}/stats`, **solo** para vendedores de oportunidades
nueva/vista/negociando sin datos o con datos de > 24 h. El motor re-puntúa sus anuncios al cambiar `actualizado_en`.
Banderas: `vendedor_sin_datos` (aún sin mirar; fuera de fiables), `vendedor_sin_valoraciones` (0 valoraciones y
0 ventas; fuera de fiables, riesgo +1,5), `vendedor_pocas_valoraciones` (< 3; +0,5), `vendedor_denunciado`
(denuncias > 0; +1,5). ≥ 10 valoraciones y nota ≥ 4,5 sin denuncias: +5 de nota. `desglose.vendedor` = resumen.

`GET /api/oportunidades` añade `min_valoraciones`, `min_nota_vendedor`, `con_valoraciones` y `solo_activos`
(por defecto sí cuando se piden solo nueva/vista: anuncio activo o reservado); cada item lleva
`"vendedor": {"valoraciones","nota","vendidos","denuncias","actualizado_en"} | null` y `estado_anuncio`.
`GET /api/oportunidades/{id}`: si la última revisión tiene > 10 min, mira el anuncio en el momento (1 petición, sin
esperar turno del limitador) y devuelve `"disponible": bool` y `"revision_al_abrir"`. El radar caduca la oportunidad
(nueva/vista) en cuanto ve el anuncio vendido o desaparecido, y revisa los anuncios con oportunidad cada 15 min.
