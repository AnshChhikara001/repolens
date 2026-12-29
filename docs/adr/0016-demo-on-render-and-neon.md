# The demo runs on Render and Neon, without the reranker

The web app runs as one Docker container on Render's free plan (512 MB), and reads the demo repos' index from a free Neon Postgres. Render builds the `Dockerfile` in the repository root.

It serves with `--no-rerank`. With the cross-encoder the app used about 860 MB on the development machine, and at most 147 MB during six live questions without it. The agent can search again, so it depends less on the order of one search: on the 29 Eval questions, Gemini 3.1 Flash-Lite found [95% of the expected files without the reranker](../../evals/results/agent-no-rerank.md). That is one run on newer code than the published results, so it shows that the demo's setup works, not that the reranker does harm. For one-shot answers, reranking raised its file recall [from 45% to 57%](../../evals/results/baseline.md), so the command line keeps it on.

`deploy/copy-index.sh` copies the local index with `pg_dump`, so the hosted Chunks are the ones the example answers were made from, and no repo is embedded twice. The six repos take 92 MB of Neon's 1 GB.

`POST /api/ask` sends a comment every 15 s while a model call runs, since a proxy may close a silent stream. The demo sets `CHAT_TIMEOUT=30`: four Gemini calls (three in the eval, one in a live question) took 122-123 s, the default 120 s limit plus a retry that answered at once.

## Considered Options

- **A Hugging Face Space:** a Docker Space needs a paid plan, and Spaces only allow outbound requests to ports 80, 443 and 8080, not Postgres's 5432.
- **Google Cloud Run:** enough memory for the reranker, but it needs a billing account with a payment method.
- **Ingesting on the host:** pays for the embeddings again and needs an ingest path in production.

## Consequences

- Render and Neon must be in the same region (Ohio). Each database call opens a connection: from India to Ohio, listing the six demo repos took 17 s.
- The demo's setup differs from the one in the README's results table, which has reranking on.
- The app sleeps after 15 idle minutes and takes about a minute to wake. A restart resets the demo limits and deletes its Run logs.
- The per-visitor limit reads `CF-Connecting-IP` (`VISITOR_ADDRESS_HEADER`), not the last `X-Forwarded-For` entry (ADR-0013). On the deployed app that entry did not identify the visitor: a sixth question in an hour was let through. Cloudflare, in front of Render, sets the header and answers 403 to a request that already has it. On a host without Cloudflare a visitor could forge it, so it is off by default.
- Gemini's free tier allows 15 requests a minute and a question takes about three, so about five questions a minute for all visitors. A question over that waits and retries for up to a minute.
- A new chunker version or demo repo needs `deploy/copy-index.sh` again, together with the deploy of its code.
- Neon runs Postgres 18 and the local database 17. Their English stemmers differ slightly ("adding" is `add` in 18 and `ad` in 17), so 94 of 8,968 Chunks have other search words. Code and embeddings are identical.
