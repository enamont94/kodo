# Kodo worker: runs missions, then launches each check in a sibling container
# through the host Docker socket (network off, read-only, no capabilities).
FROM python:3.12-slim
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-worker.txt ./
RUN pip install --no-cache-dir -r requirements-worker.txt
COPY server ./server
CMD ["python", "-m", "server.worker"]
