FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/data/pyagent \
    PYAGENT_USER_DIR=/data/pyagent

# PyAgent 0.18.3 predates FastAPI's native telemetry hook. Pin the API
# framework to the compatible generation rather than patching site-packages.
RUN pip install --no-cache-dir 'pyagent-harness[api]==0.18.3' httpx 'fastapi==0.115.12' \
    && useradd --create-home --uid 10001 pyagent \
    && mkdir -p /data/pyagent /work \
    && chown -R pyagent:pyagent /data/pyagent /work

USER pyagent
WORKDIR /work
EXPOSE 8001

CMD ["pyagent", "serve", "--host", "0.0.0.0", "--port", "8001"]
