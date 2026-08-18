FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --system whackamole && useradd --system --gid whackamole --home-dir /app whackamole \
    && mkdir -p /data /backups && chown -R whackamole:whackamole /app /data /backups

COPY --chown=whackamole:whackamole pyproject.toml README.md ./
COPY --chown=whackamole:whackamole src ./src
COPY --chown=whackamole:whackamole scripts ./scripts
RUN pip install --no-cache-dir .

USER whackamole
ENV WHACKAMOLE_DATABASE=/data/whackamole.db
VOLUME ["/data"]
EXPOSE 8000
STOPSIGNAL SIGTERM
CMD ["uvicorn", "whackamole.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*", "--timeout-graceful-shutdown", "30"]
