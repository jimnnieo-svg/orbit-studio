FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ORBIT_MODE=cloud ORBIT_DATA_DIR=/tmp/orbit-cache ORBIT_IGNORE_DOTENV=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-nanum ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir -r requirements-lock.txt
COPY app ./app
COPY web ./web
COPY deploy ./deploy
RUN useradd --create-home --uid 10001 orbit && mkdir -p /tmp/orbit-cache && chown orbit:orbit /tmp/orbit-cache
USER orbit
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/healthz',timeout=4)"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --limit-concurrency 16 --timeout-keep-alive 5"]
