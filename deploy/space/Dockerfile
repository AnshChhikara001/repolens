# The demo's Hugging Face Space (ADR-0016). It installs repolens from GitHub at COMMIT, so the
# Space holds only this file and its README.
FROM python:3.12-slim

# The full SHA of a commit on main. Changing it deploys that commit.
ARG COMMIT

RUN pip install --no-cache-dir uv && useradd --create-home --uid 1000 user && install -d -o user /app
USER user
WORKDIR /app

ADD --chown=user https://github.com/AnshChhikara001/repolens/archive/${COMMIT}.tar.gz /tmp/repolens.tar.gz
RUN tar -xzf /tmp/repolens.tar.gz --strip-components=1 && uv sync --locked --no-dev --no-cache

# Download the reranker model now, so a Space that wakes up doesn't wait for it.
ENV FASTEMBED_CACHE_PATH=/home/user/fastembed
RUN .venv/bin/python -c "from repolens.rerank import CrossEncoderReranker; CrossEncoderReranker()"

EXPOSE 7860
# One process: the demo limits count Runs in memory.
CMD [".venv/bin/repolens", "web", "--host", "0.0.0.0", "--port", "7860"]
