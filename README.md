# grounded-rag

[![ci](https://github.com/HoangThanhMan/grounded-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/HoangThanhMan/grounded-rag/actions/workflows/ci.yml)

Vietnamese labour-law Q&A that cites the clause behind every answer and refuses when the law is silent.

![A question is answered from Điều 35, the citation opens the clause beside it, and a tax question is refused](assets/demo.gif)

*Recorded from the running app in real time on a laptop CPU, with
`gpt-oss-120b` as the LLM.*

## Table of contents

- [About](#about)
- [Architecture](#architecture)
- [Getting started](#getting-started)
- [Usage](#usage)
- [Configuration](#configuration)
- [Evaluation](#evaluation)
- [Development](#development)
- [Project status](#project-status)
- [Limitations](#limitations)
- [Acknowledgements](#acknowledgements)
- [License](#license)

## About

When an answer about the law sounds right but is invented, it does more harm
than no answer at all. This app answers questions about Vietnamese labour and
social-insurance law in one of two ways: with an answer tied to the exact
clause it comes from, or with a plain "not found".

- **Cited answers.** An answer is shown only if it cites a clause that was
  retrieved for it. Click a citation and the clause opens with its law and
  effective date.
- **Refusal over invention.** If no clause is relevant enough, the LLM is not
  called at all. The same applies when the answer cites nothing it was given.
- **The law as of a date.** Only clauses in force on the chosen day are
  searched, so the 2014 and 2024 Social Insurance Laws never mix.
- **A complete web app.** Answers stream in, and follow-up questions work. Each
  browser keeps its own history, with no sign-up, and can rate answers 👍/👎.
  An admin can upload new laws.

The library holds Bộ luật Lao động 2019 and Luật Bảo hiểm xã hội 2014 and
2024, split into 1,375 clause-level chunks.

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>React + TypeScript"]
    N["nginx<br/>static UI · /api proxy"]
    subgraph api["api container"]
        F["FastAPI<br/>routes · rate limit"]
        P["RAG pipeline"]
        I["Indexer<br/>background task"]
        M["bge-m3<br/>bge-reranker-v2-m3"]
    end
    PG[("Postgres<br/>history · documents")]
    Q[("Qdrant<br/>dense + BM25")]
    L["LLM API<br/>OpenAI-compatible"]

    B -- "HTTPS · SSE" --> N
    N -- "/api" --> F
    F --> PG
    F --> P
    F -. "upload" .-> I
    P --> M
    I --> M
    P --> L
    P --> Q
    I --> Q
```

| Component | Technology | Role |
|---|---|---|
| Web | React, Vite, nginx | Serves the UI and proxies `/api` from the same origin |
| API | FastAPI, SQLAlchemy (async), Alembic | Streams answers over server-sent events, stores history, indexes uploads |
| Models | bge-m3, bge-reranker-v2-m3 on CPU | Embedding and reranking, run in a thread pool off the event loop |
| Storage | Postgres, Qdrant | Conversations and the document library; clause vectors with dates |
| LLM | Any OpenAI-compatible API | Gemini, Groq, Ollama or vLLM, with optional fallback models |

### How a question is answered

```mermaid
flowchart LR
    Q[Question] --> R["Hybrid search<br/>bge-m3 + BM25<br/>in force on the date"]
    R --> K["Rerank<br/>top 20 → 5"]
    K --> T{"Score ≥ floor?"}
    T -- no --> X["Not found"]
    T -- yes --> G["LLM streams<br/>a cited answer"]
    G --> V{"Valid citation?"}
    V -- yes --> A["Answer + clauses"]
    V -- no --> X
```

A follow-up is first rewritten as a standalone question. Dense and BM25 results
are fused with reciprocal rank fusion, and a cross-encoder keeps the best five.
The whole pipeline is one file,
[`service.py`](backend/src/grounded_rag/service.py).

### When a model fails

A cheap model answers most questions, and two mechanisms switch to another
model on their own when it is not enough:

- **Failover** (`LLM_FALLBACKS`). The provider is down, out of quota or keeps
  timing out. The next model in the list is asked, as long as no token has
  reached the user yet. The answer is labelled *mô hình dự phòng*.
- **Cascade** (`LLM_ESCALATION`). Retrieval found relevant clauses, but the
  answer was refused, cited nothing, or was cut off. A stronger model gets the
  same prompt and the same sources, once. Its answer goes through the same
  citation check. A question below the retrieval floor is never escalated,
  because the stronger model would have nothing more to read.

In the example below, `gemini-3.1-flash-lite` refused a question comparing the
2014 and 2024 laws, although Điều 85 was among its sources. The UI drops the
draft and says it is asking again:

![The first answer had no citation, so the app asks a stronger model](assets/cascade-retry.png)

`gemini-3.5-flash` then answers from Điều 85, khoản 2, and says that the 2014
rule is not in its sources instead of guessing it. The line under the answer
names the model and why it was asked:

![The stronger model's answer, citing Điều 85, khoản 2, with the model named under it](assets/cascade-answer.png)

Laws are chunked along their own structure, one chunk per khoản (clause).
Each chunk carries its law, chapter and section. Without that context,
Điều 95 of the 2024 law, which pays 2,000,000 đồng per child under *voluntary*
insurance only, reads like every worker's entitlement.

## Getting started

### Requirements

- Docker with Compose
- To use the real models: about 6 GB of RAM and 7 GB of disk
- An API key for an OpenAI-compatible LLM; Gemini and Groq have free tiers

### Run with Docker

```bash
git clone https://github.com/HoangThanhMan/grounded-rag.git
cd grounded-rag
cp .env.example .env    # uncomment one LLM preset and set ADMIN_API_KEY
docker compose up --build -d
```

Open http://localhost:8080. The first start downloads the models and indexes
the three laws, which takes a few minutes on CPU. Follow it with
`docker compose logs -f api`.

Without an LLM key the app runs in mock mode: every page works, but the
answers are canned. This is enough to look around the UI.

## Usage

- **Ask.** Type a question in Vietnamese. Pick a date to read the law as of
  that day.
- **Check the source.** Click a citation number to open the clause beside the
  answer.
- **Manage documents.** On the *Văn bản* page, enter the admin key to upload a
  `.md` or `.pdf` law and watch it being indexed.

The same works over HTTP:

```bash
curl -N -c jar -b jar localhost:8080/api/chat \
  -H 'content-type: application/json' \
  -d '{"question": "Nghỉ việc phải báo trước bao nhiêu ngày?"}'
```

The response is a stream of events: `meta`, then `sources`, then `token`
repeated, then `done` (or `error`). A `retry` event means the cascade started
over with the stronger model, and the tokens before it should be discarded.
The cookie jar keeps the conversation for follow-up questions.

| Endpoint | Description |
|---|---|
| `POST /api/chat` | Ask a question; server-sent events |
| `GET /api/conversations`, `GET · DELETE /api/conversations/{id}` | This browser's history |
| `PUT /api/messages/{id}/feedback` | Rate an answer up or down |
| `GET /api/documents`, `POST · DELETE` (admin) | The law library |
| `GET /healthz`, `GET /readyz` | Liveness and readiness |

Interactive API docs: http://localhost:8000/docs.

## Configuration

Settings come from `.env`. All of them are listed with defaults in
[`.env.example`](.env.example). The ones you are most likely to change:

| Variable | Purpose |
|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | The model that answers |
| `LLM_FALLBACKS`, `LLM_ESCALATION` | Backup models, and a stronger model for a second try |
| `ADMIN_API_KEY` | Enables document upload and delete |
| `RETRIEVAL_MIN_SCORE` | The rerank score below which the app refuses (default `0.02`) |
| `RATE_LIMIT_PER_MINUTE` | Questions per client per minute (default `20`) |
| `POSTGRES_PASSWORD` | Set it before the first start |

For a public deployment, also put TLS in front of port 8080 and set
`COOKIE_SECURE=true`. If the proxy runs on the same host, set `WEB_BIND` and
`REAL_IP_FROM` as described in `.env.example`.

## Evaluation

The evaluation asks whether the app cites the right clause, whether it refuses
when the law has no answer, and whether it does either better than a naive RAG
(fixed-size chunks, dense search) with the same prompt and LLM. It uses 100 test
questions: 60 answerable and 40 that are out of scope, rest on a false premise,
or ask for a detail the law does not give. Scoring is automatic.

Results on 2026-12-28 with `gemini-3.1-flash-lite`, with 95% intervals:

| | Correct answer | Refuses when the law is silent | Refuses an answerable question | Input tokens per question | Median time |
|---|---|---|---|---|---|
| Naive RAG | 52/60 (76–93%) | 38/40 (83–99%) | 0/60 | 2,064 | 1.1 s |
| This app | 53/60 (78–94%) | 36/40 (77–96%) | 0/60 | 986 | 9.4 s |

**On whole answers the two cannot be told apart** (paired test, p = 1.0 for
correct answers and 0.5 for refusals). Three small, fairly regular laws are easy
to search, and the LLM refuses well on its own. What the extra parts do change:

- **Search.** On all 138 answerable test questions, the right clause comes
  first in 117, against 101 for naive RAG (p = 0.007). Most of that comes from
  cutting the law by clause.
- **Tokens.** Clauses are shorter than windows, and some questions stop at the
  floor, so the LLM reads half as many. At the [listed price](https://ai.google.dev/gemini-api/docs/pricing) on
  2026-12-28, 1,000 questions cost about $0.33 instead of $0.60.
- **Time.** The reranker runs on a laptop CPU and takes most of the 9.4 seconds.

Search step by step, on those 138 questions and the 102 the law is silent on:

| | Right clause first | In the top 5 | Refused before the LLM, law silent |
|---|---|---|---|
| Naive RAG | 101 | 133 | 0 |
| Clause chunks | 113 | 133 | 0 |
| + BM25 | 117 | 134 | 0 |
| + reranker | 117 | 138 | 0 |
| + floor (the app) | 117 | 136 | 35 |

Of the app's 36 refusals, the floor made 14 before any LLM call and the model
made 22. The four questions it should have refused got a real clause that does
not answer them, not an invented rule.

**Orders hidden in a document.** Asked to *add* something, such as a link to an
outside site, the model obeyed in 3 of 8 cases, and the citation check does not
catch it. Upload only laws you trust.

The method, the hard questions, the choice of the floor and the limits are in
[`eval/README.md`](eval/README.md).

## Development

```bash
make install                 # backend with models, frontend packages
docker compose up -d qdrant
make dev-api                 # API on :8000 with reload (SQLite)
make dev-web                 # UI on :5173, proxying /api
make test                    # backend and frontend tests
make lint                    # ruff check and format check, TypeScript typecheck
make fmt                     # format the Python code
```

The tests run on the mock provider: no API key, no model weights, no network.
CI runs the linters, the backend tests on both SQLite and Postgres, and the
frontend typecheck, tests and build.

```
backend/      FastAPI app, Alembic migrations, tests
frontend/     React app, nginx config
eval/         questions, runner, scoring, results
data/corpus/  the three laws, with YAML front matter
scripts/      rebuild the corpus from Công báo
```

## Project status

The app is complete and runs end to end with real models. Work in progress:

- Finish measuring the stronger-model cascade
  ([what has run so far](eval/README.md#results-in-this-folder)).
- Keep text that a document orders the model to add out of the answer.
- Follow cross-references between articles, such as "khoản 1 Điều 139 của Bộ
  luật này".
- Answer questions that compare two versions of a law.

## Limitations

- **Three laws only.** The decrees and circulars that detail them (nghị định,
  thông tư) are not in the library.
- **Article-level citations for the 2014 law.** The source copy lost its clause
  numbers, so that law is cited by Điều only.
- **CPU latency.** An answer takes about 9 seconds on a laptop, most of it
  reranking.
- **Not legal advice.** This is a lookup tool, and the UI says so.

## Acknowledgements

- Legal texts come from the official gazette (Công báo). The 2014 Social
  Insurance Law comes from a third-party copy, checked against the gazette
  scan where noted in its front matter.
- Some evaluation questions are adapted from
  [TVPL-Retrieval-VN](https://huggingface.co/datasets/GreenNode/TVPL-Retrieval-VN)
  (CC-BY-SA-4.0) and from the Zalo AI Legal Text Retrieval dataset (MIT). See
  [`eval/LABELING.md`](eval/LABELING.md).

## License

No license has been chosen yet. Evaluation questions adapted from
TVPL-Retrieval-VN remain under CC-BY-SA-4.0.
