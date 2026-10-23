# Edwin server image.   docker compose up -d   (see INSTALL.md → Docker)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 EDWIN_DATA_DIR=/data EDWIN_HOST=0.0.0.0
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 iputils-ping \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt pyproject.toml ./
RUN pip install -r requirements.txt && python -m playwright install --with-deps chromium
COPY . .
RUN pip install -e .
EXPOSE 8750
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8750/health')"
CMD ["python", "-m", "edwin", "serve"]
