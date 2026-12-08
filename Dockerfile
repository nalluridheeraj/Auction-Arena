FROM node:24-bookworm-slim AS web
WORKDIR /arena/apps/web
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /arena/apps/backend
COPY apps/backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --shell /usr/sbin/nologin arena
COPY apps/backend/alembic.ini ./
COPY apps/backend/alembic ./alembic
COPY apps/backend/arena ./arena
COPY --from=web /arena/apps/web/dist /arena/apps/web/dist
RUN chmod -R a+rX /arena/apps
USER arena
EXPOSE 8000
CMD ["uvicorn", "arena.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws-max-size", "8192", "--no-access-log"]
