FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FORWARDED_ALLOW_IPS=127.0.0.1 \
    BASE_DIR=/atelier/base \
    DATA_DIR=/atelier/data

WORKDIR /app
COPY pyproject.toml constraints.txt README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir -c constraints.txt . && rm -rf /app/src /app/build

# Unprivileged user; docker-compose.yml replaces it with PUID:PGID.
USER 10001:10001
EXPOSE 3060

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:3060/healthz', timeout=4).status == 200 else 1)"]

# The h11 option: Generate asks with the paths of all references; the default for address and headers is 16 KB.
CMD ["sh", "-c", "exec uvicorn visuai_atelier.main:create_app --factory --host 0.0.0.0 --port 3060 --timeout-graceful-shutdown 4 --h11-max-incomplete-event-size 65536 --proxy-headers --forwarded-allow-ips \"$FORWARDED_ALLOW_IPS\""]
