FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-noto-cjk tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY VERSION ./VERSION
RUN pip install --no-cache-dir .

CMD exec gunicorn --bind :${PORT} --workers 1 --threads 4 --timeout 240 todo_sync.app:app
