# 1) la web (React + Vite) se compila aparte y solo se copia web/dist
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --include=dev
COPY web/ ./
RUN npm run build

# 2) API, procesos y web compilada
FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Europe/Madrid
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Solo para el canal experimental del negociador (navegador): docker compose build --build-arg CON_NAVEGADOR=1
ARG CON_NAVEGADOR=0
RUN if [ "$CON_NAVEGADOR" = "1" ]; then python -m playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/*; fi
COPY segundea ./segundea
COPY db ./db
COPY scripts ./scripts
COPY --from=web /web/dist ./web/dist
EXPOSE 8740
