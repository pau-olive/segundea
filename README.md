<p align="center"><img src="docs/cover.png" alt="Segundea" width="100%"></p>

# Segundea

Radar del mercado de segunda mano (Wallapop primero) para quien compra y revende: calcula el precio real de
cada producto según su estado, ordena las oportunidades por beneficio neto y prepara la negociación en
borrador, sin comprar ni enviar nada sin tu visto bueno.

![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue)
![Python 3.11](https://img.shields.io/badge/python-3.11-3776ab)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![React](https://img.shields.io/badge/web-React%20%2B%20Vite-61dafb)
![Estado](https://img.shields.io/badge/estado-funcional%20con%20demo-brightgreen)

**Demo en el navegador (datos simulados, sin servidor):** https://pau-olive.github.io/segundea/

## Qué hace

- **Normaliza cada anuncio** a una ficha de producto (modelo + configuración, p. ej. «PS5 Digital» o
  «iPhone 13 128 GB») y un grado de estado A-D, con extras (mandos, caja, batería) y problemas (iCloud,
  pantalla rota, «para piezas»). Funciona con reglas; la IA es opcional.
- **Tasa con ventas, no con lo que se pide**: detecta qué anuncios se vendieron (vendido, reservado y
  desaparecido, bajadas de precio), les da un peso y calcula por ficha y grado la mediana, el p40, la
  confianza, la tendencia y una curva precio-días-probabilidad de venta (análisis de supervivencia).
- **Oportunidades con números de verdad**: vía A (revender tal cual) y vía B (con un arreglo barato), con
  envíos, comisiones, horas, IVA del régimen de bienes usados (REBU), pérdidas esperadas y riesgo. Las
  ordena por una nota que penaliza vendedores sin valoraciones, precios sospechosos y poca confianza.
- **Negociador en modo borrador**: calcula apertura, escalera de ofertas y máximo para cada anuncio,
  redacta el primer mensaje y propone la respuesta a lo que conteste el vendedor. Nada sale sin aprobarlo.
- **Después de comprar**: stock, publicación, bajadas de precio recomendadas, envíos con plazos, atención a
  compradores (también en borrador) y una contabilidad orientativa (libro, IVA REBU, modelos 303 y 130,
  umbrales DAC7).
- **Modo demo** con más de 500 anuncios inventados que pasan por la tubería real: se ve todo funcionando
  sin claves, sin Wallapop y sin datos de nadie.

## Capturas

Capturas reales de la web contra la API en modo demo (`scripts/capturas.py`). Todos los anuncios,
vendedores y cifras son inventados.

| Inicio | Oportunidades |
|---|---|
| ![Inicio](docs/screenshots/02-inicio.png) | ![Oportunidades](docs/screenshots/03-oportunidades.png) |

| Detalle de una oportunidad | Ficha de mercado |
|---|---|
| ![Detalle](docs/screenshots/04-detalle-oportunidad.png) | ![Ficha de mercado](docs/screenshots/06-ficha-mercado.png) |

| Negociación en borrador | Mercado |
|---|---|
| ![Negociación](docs/screenshots/08-negociacion-borrador.png) | ![Mercado](docs/screenshots/05-mercado.png) |

## Arquitectura

```mermaid
flowchart LR
    W[(Wallapop)] -->|radar: búsquedas y seguimiento| A[anuncios]
    D[modo demo: anuncios inventados] --> A
    A --> N[normalizar: ficha + grado]
    N --> M[mercado: ventas, precios, curva]
    M --> O[oportunidades: vías A/B, costes, nota]
    O --> NEG[negociador: borradores]
    O --> API[API FastAPI]
    NEG --> API
    M --> API
    API --> WEB[web React]
    T[tareas: tasar / actualizar] --> M
    API --> T
    O --> AV[avisos: Telegram, ntfy, push]
    PG[(PostgreSQL)] --- A & M & O & NEG
```

- Cada pieza es un proceso independiente (`python -m segundea <comando>`) que comparte una base PostgreSQL:
  `radar`, `motor` (normalizar, ventas, precios, oportunidades), `tareas` (botones de tasar y actualizar),
  `avisos`, `negociador` y `api`. Todos se registran en la tabla `salud` y no mueren por un error puntual.
- Toda petición a Wallapop pasa por un limitador de tipo cubo de fichas compartido en la base; ante un
  403/429/captcha se frena 30 minutos.
- La API sirve también la web compilada y exige un token Bearer (o usuario y contraseña) en todo salvo
  `/api/salud`.
- Las firmas entre módulos, las tablas y todos los endpoints están en [docs/CONTRATO.md](docs/CONTRATO.md).

## Tecnologías

- Python 3.11, FastAPI, Uvicorn, psycopg 3 con pool
- PostgreSQL 16 (`pg_trgm` para buscar fichas y anuncios parecidos)
- React 18, TypeScript, Vite, React Router, uPlot
- Pytest (más de 600 pruebas), Playwright (canal experimental y capturas)
- Docker Compose; GitHub Actions para la demo simulada en Pages
- Opcional: API de Anthropic (Claude) para leer fotos, casos dudosos y el asistente

## Puesta en marcha

### Opción 1: Docker (lo más rápido)

Requisitos: Docker con Compose.

```bash
git clone https://github.com/pau-olive/segundea.git && cd segundea
cp .env.example .env                 # ya viene en modo demo (SEGUNDEA_DEMO=1)
docker compose up -d --build         # base, siembra de la demo, API y cola de tareas
```

Abre http://127.0.0.1:8740 y entra con usuario `demo` y contraseña `demo`. Si los puertos 5442 u 8740
están ocupados, cambia `PG_PUERTO` y `SEGUNDEA_PUERTO` en `.env`. En modo demo, cada `up` vuelve a sembrar
la base desde cero.

### Opción 2: en local (desarrollo)

Requisitos: Python 3.11, Node 20 o superior y PostgreSQL 16 (o solo la base con Docker).

```bash
git clone https://github.com/pau-olive/segundea.git && cd segundea
cp .env.example .env
docker compose up -d db              # solo PostgreSQL (o usa el tuyo y ajusta DATABASE_URL)

python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

(cd web && npm ci --include=dev && npm run build)

python -m segundea demo              # migra y siembra la demo: ~550 anuncios inventados (BORRA datos)
python -m segundea api &             # web + API en http://127.0.0.1:8740 (usuario demo / demo)
python -m segundea tareas            # cola de botones (tasar, actualizar)
```

Todos los comandos leen `.env` solos (python-dotenv). La API escucha en `127.0.0.1` y en el puerto
`SEGUNDEA_PUERTO` (8740 por defecto).

Sin Python ni base de datos también puedes ver la web en modo simulado: `cd web && npm ci --include=dev &&
npm run dev:mock` (o la [demo en Pages](https://pau-olive.github.io/segundea/)).

### Pruebas

```bash
python scripts/pruebas.py                    # cada fichero contra su propia base segundea_*_test, nueva
python scripts/pruebas.py test_mercado       # solo uno
```

Las pruebas del canal del negociador usan páginas HTML falsas servidas en local y necesitan Chromium
(`python -m playwright install chromium`); si no está, se saltan. La prueba contra Wallapop real
(`test_tareas_real.py`) solo corre con `SEGUNDEA_PRUEBA_REAL=1`.

### Modo real

Con `SEGUNDEA_DEMO=0`, credenciales propias en `.env` y `docker compose --profile real up -d --build`
arrancan además el radar, el motor, los avisos y el negociador. El negociador sigue en modo borrador
salvo que se cambie el ajuste `negociador_modo` (ver
[segundea/negociador/MODO_AUTO.md](segundea/negociador/MODO_AUTO.md) y sus avisos).

## Uso

Tasar un producto desde la API (también hay botón «Tasar» en Mercado):

```bash
T=demo-token-cambia-esto
curl -s -X POST http://127.0.0.1:8740/api/tasar -H "Authorization: Bearer $T" \
     -H 'Content-Type: application/json' -d '{"texto":"Nintendo Switch OLED blanca con caja, como nueva"}'
# {"tarea_id": 1}
curl -s http://127.0.0.1:8740/api/tareas/1 -H "Authorization: Bearer $T"
# ... "mensaje": "Para ganar lo mínimo, no pagues más de 152 €.", "mercado": {"precio": 235, "rango": [235, 260], ...}
```

Las mejores oportunidades con vendedor valorado y la respuesta que propondría el negociador:

```bash
curl -s "http://127.0.0.1:8740/api/oportunidades?orden=beneficio&con_valoraciones=true&limit=5" -H "Authorization: Bearer $T"
curl -s -X POST http://127.0.0.1:8740/api/negociaciones/1/mensaje -H "Authorization: Bearer $T" \
     -H 'Content-Type: application/json' -d '{"de":"vendedor","texto":"Lo mínimo son 280"}'
# el bot deja su contraoferta como borrador ("enviado": false) hasta que la apruebes
```

Documentación interactiva de la API: http://127.0.0.1:8740/api/docs

## Estructura del repositorio

```
segundea/            paquete Python (un subpaquete por pieza)
  radar/             búsquedas, detalle, seguimiento, republicados, reputación de vendedores
  normalizar/        catálogo de productos, grado de estado, extras y problemas (reglas + IA opcional)
  mercado/           ventas detectadas, precios por ficha y grado, curva de tiempo de venta
  oportunidades/     vías A/B, costes, banderas de riesgo, nota, simulador
  negociador/        estrategia, redactor, lector de respuestas, canal experimental
  atencion/          respuestas a compradores de lo que vendes
  contabilidad/      libro, IVA REBU, modelos 303/130, DAC7, exportación CSV/XLSX
  avisos/            Telegram, ntfy, push, vigilante de salud, resumen diario
  asistente/         chat con herramientas sobre los datos (requiere clave de Anthropic)
  api/               FastAPI: rutas, auth, web estática
  demo.py            siembra de la demo con anuncios inventados
db/                  schema.sql y migraciones
web/                 React + Vite (modo simulado incluido: VITE_MOCK=1)
tests/               pruebas por módulo (pytest)
scripts/             pruebas.py, capturas.py, laboratorio_precios.py, semilla.py
docs/                contrato entre piezas, portada y capturas
```

## Decisiones técnicas

- **Precio conservador y basado en ventas.** El precio para decidir está entre el p40 y la mediana de
  lo que se vende, no de lo que se pide. Con menos de cinco comparables la confianza es baja y nunca se
  recomienda comprar. `scripts/laboratorio_precios.py` valida los cambios del modelo «sin mirar el futuro»
  (origen móvil por bloques temporales) y solo se adoptan los que mejoran en las dos mitades del periodo.
- **Ventas inferidas con peso.** Wallapop no dice qué se vendió: un anuncio marcado como vendido pesa más
  que uno que desaparece, y uno que desaparece tras bajar de precio o estar reservado, más que uno que
  desaparece sin más. Así el mercado no se contamina con anuncios retirados.
- **Todo funciona sin IA.** Normalizar, tasar, puntuar y negociar son reglas deterministas y probadas;
  la IA (Haiku/Opus) solo entra si se activa a propósito y hay clave, para fotos y casos dudosos.
- **Borrador por defecto, topes duros siempre.** El negociador y la atención a compradores redactan; enviar
  requiere cambiar un ajuste explícito, y aun así hay horario, ritmo humano, límites por hora y un freno
  que no se quita solo. En modo demo la API rechaza cualquier modo que no sea borrador.
- **Procesos que no mueren.** Cada bucle captura sus errores, los registra en `salud` y sigue; un vigilante
  avisa cuando algo lleva demasiado sin latir. La cola de tareas ejecuta cada botón aislado y con tiempo
  máximo, con límite por hora y enfriamiento para no machacar la plataforma.

## Estado y siguientes pasos

Funcional: la tubería completa, la API, la web y la demo están probadas (las pruebas pasan desde un clon
limpio). Lo que queda, con honestidad:

- La app Android (Expo) que consume esta misma API no está incluida en este repositorio; la API conserva
  las rutas de actualización OTA (`/api/app/...`).
- El canal que envía mensajes por Wallapop con un navegador es experimental y está apagado: automatizar el
  chat puede ir contra las condiciones de la plataforma.
- Solo se cubren tres nichos (consolas, móviles y Lego) con su catálogo de reglas; añadir uno nuevo
  requiere ampliar `normalizar/catalogo.py` y sus pruebas.
- Las fuentes externas (eBay vendidos, Back Market) dependen de páginas públicas que cambian a menudo.
- La contabilidad es orientativa y está pensada para revisarla con una gestoría.

## Licencia

MIT. Ver [LICENSE](LICENSE).

## Autor

Pau Olivé - https://pau-olive.github.io - https://github.com/pau-olive
