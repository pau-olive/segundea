"""Configuración desde entorno (.env). Los ajustes de negocio viven en la tabla `ajustes`."""
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://segundea:segundea@127.0.0.1:5442/segundea")
API_TOKEN = os.environ.get("SEGUNDEA_TOKEN", "")          # token Bearer de la web/app (un solo usuario)
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
NTFY_URL = os.environ.get("NTFY_URL", "")                 # alternativa a Telegram, p.ej. https://ntfy.sh/segundea-xxxx
MODELO_ASISTENTE = os.environ.get("MODELO_ASISTENTE", "claude-opus-5-5")
MODELO_LECTOR = os.environ.get("MODELO_LECTOR", "claude-haiku-5-5")
# Modo demo: datos inventados (python -m segundea demo), nada sale a Wallapop y el negociador solo propone borradores.
DEMO = os.environ.get("SEGUNDEA_DEMO", "") == "1"
# Carpeta de datos (justificantes, navegador del negociador, APK/OTA). Por defecto ./datos junto al código.
DATOS_DIR = os.environ.get("SEGUNDEA_DATOS", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "datos"))
