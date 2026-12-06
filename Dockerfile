FROM node:22-bookworm-slim AS remote
WORKDIR /app/remote
COPY remote/package*.json ./
RUN npm ci
COPY remote ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY VERSION ./VERSION
COPY core ./core
COPY --from=remote /app/remote/dist ./remote/dist
ENV OPENROOM_DB=/data/openroom.sqlite3 OPENROOM_CONFIG_DIR=/data/config
USER 10001:10001
CMD ["uvicorn","core.main:app","--host","0.0.0.0","--port","8765"]
