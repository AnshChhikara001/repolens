# The agent without the reranker

Recorded 2026-12-29 with `repolens eval --no-rerank` on all 29 [Eval questions](../questions.toml), one run, at commit `6fba67f`. The hosted demo also runs without the reranker, but with a `CHAT_TIMEOUT` of 30 s instead of the 120 s used here ([ADR-0016](../../docs/adr/0016-demo-on-render-and-neon.md)).

**Not a comparison of reranking on and off.** The [last results with reranking](tests-below-source.md) (84% file recall, 72% symbol recall) are from 2026-10-03, and the code has changed since. A comparison needs both setups run on the same commit.

Three questions took over 2 minutes. In each, one Gemini call took 122-123 s: the 120 s `CHAT_TIMEOUT`, then a retry that answered.

Model: gemini-3.1-flash-lite · Reranking: off · Agent steps: 8

| Metric | Value |
|---|---|
| Questions | 29 (0 errors) |
| Citation validity | 119/119 (100%) |
| Expected-file recall | 95% |
| Expected-symbol recall | 87% (29 questions) |
| Found nothing | 0/29 (0%) |
| Model latency | 20.4s mean |
| Run time | 21.9s mean |
| Tokens | 15,272 in / 535 out mean |
| Est. cost | $0.0046 mean, $0.1340 total |

| Question | Files | Symbols | Citations valid | Findings | Model s | Run s | Tokens in / out | Est. cost |
|---|---|---|---|---|---|---|---|---|
| typer-params-to-options | 1/2 | 1/2 | 5/5 | 4 | 15.6 | 16.3 | 13,905 / 687 | $0.0045 |
| typer-single-command | 1/1 | 1/1 | 1/1 | 1 | 4.0 | 4.7 | 12,682 / 213 | $0.0035 |
| typer-enum-choices | 1/1 | 1/2 | 4/4 | 3 | 4.5 | 5.6 | 18,488 / 500 | $0.0054 |
| typer-context-parameter | 1/1 | 2/2 | 4/4 | 3 | 5.2 | 7.0 | 31,727 / 516 | $0.0087 |
| typer-annotated | 1/1 | 1/1 | 6/6 | 5 | 43.5 | 44.6 | 18,790 / 784 | $0.0059 |
| typer-pretty-exceptions | 1/1 | 2/2 | 5/5 | 3 | 147.8 | 149.6 | 17,671 / 575 | $0.0053 |
| typer-rich-help | 1/2 | 1/1 | 4/4 | 2 | 4.0 | 4.9 | 13,669 / 456 | $0.0041 |
| typer-did-you-mean | 1/1 | 1/1 | 4/4 | 3 | 5.1 | 7.0 | 27,092 / 516 | $0.0075 |
| typer-install-completion | 1/1 | 2/3 | 4/4 | 3 | 3.9 | 5.0 | 9,365 / 532 | $0.0031 |
| typer-cli-runner | 1/1 | 2/2 | 2/2 | 2 | 3.4 | 3.9 | 6,794 / 335 | $0.0022 |
| typer-find-app | 1/1 | 1/1 | 4/4 | 4 | 4.0 | 4.6 | 6,935 / 646 | $0.0027 |
| ky-retry-decision | 1/2 | 1/1 | 8/8 | 6 | 126.2 | 126.9 | 15,248 / 872 | $0.0051 |
| ky-retry-after | 2/2 | 1/2 | 6/6 | 3 | 19.5 | 21.3 | 17,503 / 624 | $0.0053 |
| ky-retry-delay | 1/1 | 1/1 | 6/6 | 4 | 10.3 | 11.0 | 13,527 / 695 | $0.0044 |
| ky-timeout | 2/2 | 1/2 | 3/3 | 3 | 4.0 | 5.2 | 17,857 / 407 | $0.0051 |
| ky-before-request-hooks | 1/1 | 1/1 | 6/6 | 3 | 4.1 | 5.4 | 12,189 / 590 | $0.0039 |
| ky-extend | 2/2 | 1/2 | 3/3 | 3 | 4.1 | 4.7 | 15,414 / 440 | $0.0045 |
| ky-json-body | 1/1 | 1/1 | 2/2 | 2 | 4.1 | 16.0 | 15,959 / 343 | $0.0045 |
| ky-prefix-base-url | 1/1 | 1/1 | 2/2 | 2 | 6.4 | 7.3 | 16,695 / 335 | $0.0047 |
| ky-max-response-size | 1/1 | 1/1 | 4/4 | 3 | 4.7 | 5.8 | 16,892 / 461 | $0.0049 |
| flask-make-response | 1/1 | 1/1 | 5/5 | 5 | 5.3 | 5.9 | 13,498 / 698 | $0.0044 |
| flask-before-request | 1/1 | 2/2 | 5/5 | 2 | 126.4 | 127.6 | 6,874 / 508 | $0.0025 |
| flask-find-app | 1/1 | 1/1 | 4/4 | 4 | 4.2 | 5.3 | 14,132 / 582 | $0.0044 |
| httpx-redirect | 1/1 | 2/2 | 4/4 | 3 | 3.7 | 5.4 | 6,761 / 600 | $0.0026 |
| httpx-digest-auth | 1/1 | 2/2 | 3/3 | 1 | 3.7 | 4.8 | 6,931 / 351 | $0.0023 |
| httpx-content-decoding | 2/2 | 2/2 | 5/5 | 3 | 9.5 | 11.4 | 19,915 / 586 | $0.0059 |
| zod-unknown-keys | 1/1 | 1/1 | 4/4 | 3 | 5.2 | 6.4 | 29,088 / 587 | $0.0082 |
| zod-discriminated-union | 1/1 | 0/2 | 3/3 | 3 | 4.3 | 4.9 | 11,685 / 523 | $0.0037 |
| zod-treeify-error | 1/1 | 1/1 | 3/3 | 3 | 5.2 | 6.0 | 15,590 / 542 | $0.0047 |
