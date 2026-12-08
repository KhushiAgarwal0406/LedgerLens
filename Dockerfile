# ---- frontend build ----
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npx vite build

# ---- runtime ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/requirements-core.txt backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /app/frontend/dist /app/frontend/dist
RUN mkdir -p /app/data /app/artifacts/models
EXPOSE 8000
# bootstrap is idempotent: it generates/trains only what is missing, then (re)loads and scores
CMD ["sh", "-c", "python -m scripts.bootstrap $LEDGERLENS_BOOTSTRAP_ARGS && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2"]
