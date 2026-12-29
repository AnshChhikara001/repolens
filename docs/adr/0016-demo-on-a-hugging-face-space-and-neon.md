# The demo runs on a Hugging Face Space and Neon

The web app runs as one Docker container on a free Hugging Face Space, and reads the demo repos' index from a free Neon Postgres. This brings back the hosting of [ADR-0009](0009-free-hosting-topology.md), without Streamlit and Langfuse.

The Space holds two files, `deploy/space/Dockerfile` and `deploy/space/README.md`. The Dockerfile installs repolens from GitHub at one commit with the locked dependencies, so the running code is always a known commit, and changing `COMMIT` deploys another. The reranker model is downloaded into the image: on first use it took 49 s, which a visitor would wait after each restart.

`deploy/copy-index.sh` copies the local index with `pg_dump`, so the hosted Chunks are the ones the example answers were made from, and no repo is embedded twice. The six repos take 95 MB.

`POST /api/ask` sends a comment every 15 s while a model call runs. One Gemini call took 52 s in a test with the real model, and a proxy may close a stream that is silent for that long.

## Considered Options

- **Vercel or another serverless host:** the demo limits count Runs in memory, and the app with its reranker model used about 860 MB of memory, so it needs one long-lived process.
- **Pushing the whole repository to the Space:** the Space's settings would sit at the top of the GitHub README.
- **Ingesting on the Space:** pays for the embeddings again and needs an ingest path in production.

## Consequences

- A merge doesn't deploy. Set `COMMIT` in the Space's Dockerfile to the new commit.
- A new chunker version or demo repo needs `deploy/copy-index.sh` again, together with the deploy of its code.
- A restart of the Space resets the demo limits and deletes its Run logs.
