FROM node:24-slim AS node_runtime

FROM python:3.12-slim

# Provide Node.js 24 (required for built-in node:sqlite) alongside Python 3.12
COPY --from=node_runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node_runtime /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Node.js dependencies (including TypeScript compiler for build)
COPY task2-inbox-agent/package*.json ./task2-inbox-agent/
RUN cd task2-inbox-agent && (npm ci || npm install)

COPY ui/package*.json ./ui/
RUN cd ui && (npm ci || npm install)

# Copy application source
COPY . .

# Pre-compile TypeScript backends & UI client, then prune devDependencies
RUN cd task2-inbox-agent && npm run build && npm prune --omit=dev \
 && cd /app/ui && npm run build && npm prune --omit=dev

ENV PYTHONUNBUFFERED=1 \
    SKIP_UI_BUILD=1 \
    USE_COMPILED_JS=1 \
    UI_HOST=0.0.0.0 \
    UI_PORT=3000

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.getenv('PORT') or os.getenv('UI_PORT', '3000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)" || exit 1

CMD ["python", "main.py"]
