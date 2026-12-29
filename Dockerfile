# The public demo on Render (ADR-0016). Copies only what the app needs, so a local .env can't
# end up in the image.
FROM python:3.12-slim

RUN pip install --no-cache-dir uv && useradd --create-home user && install -d -o user /app
USER user
WORKDIR /app

COPY --chown=user pyproject.toml uv.lock README.md LICENSE ./
COPY --chown=user src ./src
RUN uv sync --locked --no-dev --no-cache

# A Gemini call sometimes hangs, and a retry answers at once, so don't wait the default 120 s.
ENV CHAT_TIMEOUT=30

# Render's proxies add their own addresses to X-Forwarded-For. Cloudflare, in front of Render, sets
# this header and refuses a request that already has it.
ENV VISITOR_ADDRESS_HEADER=CF-Connecting-IP

# Needs DATABASE_URL, OPENAI_API_KEY and GOOGLE_API_KEY. Render sets PORT. One process: the demo limits count Runs in memory.
CMD exec .venv/bin/repolens web --host 0.0.0.0 --port "${PORT:-10000}" --no-rerank
