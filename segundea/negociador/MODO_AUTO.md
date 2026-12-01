# Negociador: modos de envío (experimental)

Por defecto el negociador trabaja en modo **borrador**: prepara la apertura, el máximo y cada mensaje, y
no envía nada. Es el único modo disponible en la demo (`SEGUNDEA_DEMO=1`) y el recomendado.

El código incluye un canal experimental (`canal_wallapop.py`) que usaría un navegador propio
(Playwright + Chromium headless, perfil persistente en `<SEGUNDEA_DATOS>/navegador-wallapop/perfil`,
español, Europe/Madrid). Selectores en `selectores.py`; capturas en `…/navegador-wallapop/capturas/`.

## Modos (`ajustes.negociador_modo`)
- `borrador` (por defecto): no toca la plataforma. El usuario ve los borradores en la web y los aprueba o
  los reescribe.
- `aprobado`: envía **solo** lo que el usuario aprobó (`aprobar_mensaje`) o escribió él, y lee las
  respuestas (la siguiente respuesta del bot queda otra vez en borrador).
- `auto`: envía también los borradores del bot a su hora (`programado_para`), salvo los de negociaciones
  en `humano` o `cerrada`, que siempre esperan al usuario.

Topes duros siempre: 9-22 h (hora de España), `mensajes_hora` (20), `chats_nuevos_dia`, pausas al azar y
escritura tecla a tecla. Ante captcha, aviso de la cuenta, falta de sesión, botón que no aparece o mensaje
que no se confirma: freno (`limitador` `wallapop_chat`), aviso con captura, y **no se reintenta solo**.

## Activarlo (bajo tu responsabilidad)
1. Instalar Chromium para Playwright (`python -m playwright install --with-deps chromium`).
2. Dar sesión al navegador con un fichero de cookies exportado
   (`python -c "from segundea.negociador import canal_wallapop as c; print(c.iniciar_sesion(cookies='cookies.json'))"`)
   o con `WALLAPOP_EMAIL` / `WALLAPOP_PASSWORD` en `.env`. Si la plataforma pide un código, se mete con
   `POST /api/wallapop/codigo {"codigo":"123456"}`.
3. Comprobar sin escribir nada: `c.diagnostico(url=...)` deja capturas de cada paso.
4. Encender con `PUT /api/ajustes {"negociador_modo": "aprobado"}`. Si se frena: revisar el aviso y la
   captura, arreglar y reanudar con `POST /api/wallapop/reanudar`.

Aviso: automatizar el chat puede ir contra las condiciones de uso de la plataforma y acabar con la cuenta
limitada. Por eso el modo por defecto es borrador, los topes son bajos y hay freno a la primera cosa rara.
