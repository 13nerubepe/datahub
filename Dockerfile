# 1. Interface Angular
FROM node:24-slim AS interface
WORKDIR /app
ENV NG_CLI_ANALYTICS=false
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY angular.json tsconfig*.json .postcssrc.json ./
COPY public ./public
COPY src ./src
RUN npm run build

# 2. Serveur Python, qui sert aussi l'interface
FROM python:3.13-slim
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=interface /app/dist /app/dist
RUN useradd --system datahub && mkdir -p data && chown datahub data
USER datahub
# Les sources de démonstration sont recréées à chaque démarrage. L'entrepôt, lui, est dans PostgreSQL.
CMD ["sh", "-c", "python -m app.demo && exec python -m app"]
