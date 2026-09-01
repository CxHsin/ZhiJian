FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY backend/pyproject.toml ./pyproject.toml
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY worker ./worker

RUN pip install --no-cache-dir .

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn app.main:app --host \"${API_HOST:-127.0.0.1}\" --port \"${API_PORT:-8000}\""]
