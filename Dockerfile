FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf /app/src

# Unprivileged by default; docker-compose sets the user to PUID:PGID so that
# files on the NAS get the right owner.
USER 10001:10001
EXPOSE 3060

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:3060/healthz', timeout=4).status == 200 else 1)"]

CMD ["sh", "-c", "exec uvicorn visuail_atelier.main:create_app --factory --host 0.0.0.0 --port 3060 --proxy-headers --forwarded-allow-ips \"$FORWARDED_ALLOW_IPS\""]
