# Soak: FastAPI app with prebuilt static frontends (app/static/landing, app/static/dashboard).
# Build: docker buildx build --platform linux/amd64 -t soak:1.0.0 --load .
# All settings come from environment variables at run time. No secrets are baked in.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install -r requirements.txt

RUN groupadd --system --gid 10001 soak \
    && useradd --system --uid 10001 --gid soak --no-create-home --shell /usr/sbin/nologin soak

COPY --chown=soak:soak app ./app
# public rain cache (Open-Meteo); writable by the app user, rebuilt on first start
RUN mkdir -p /srv/.cache && chown soak:soak /srv/.cache
ENV SOAK_CACHE_DIR=/srv/.cache

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
