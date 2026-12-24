# Kodo worker: runs missions and starts one disposable container per mission
# through the host Docker socket. Mission containers never receive that socket.
FROM python:3.12-slim
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY requirements.txt kodo.json ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server ./server
CMD ["python", "-m", "server.worker"]
