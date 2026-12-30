# grounded-rag

[![ci](https://github.com/HoangThanhMan/grounded-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/HoangThanhMan/grounded-rag/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-101a33?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-101a33?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-101a33?logo=react&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-101a33?logo=qdrant&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-101a33?logo=postgresql&logoColor=white)

Ask about Vietnamese labour law, and get an answer with the exact clause behind it, or an honest "not found".

![A question is answered from Điều 35, the citation opens the clause beside it, and a tax question is refused](assets/demo.gif)

*Recorded from the running app in real time, on a laptop.*

## Contents

- [Why it exists](#why-it-exists)
- [What you can do](#what-you-can-do)
- [Try it](#try-it)
- [How it works](#how-it-works)
- [How well it works](#how-well-it-works)
- [Built with](#built-with)
- [Limitations](#limitations)
- [Sources and license](#sources-and-license)

## Why it exists

AI chatbots can sound sure and still be wrong. With the law, an invented rule does more harm than no answer at all.

So this app follows one simple rule: **no source, no answer.** Every answer points to the clause it comes from. If the law
says nothing about the question, the app says so.

This approach is called RAG (retrieval-augmented generation): first search trusted documents, then let a language model
write the answer from what was found.

## What you can do

- **Ask in Vietnamese**, and ask follow-up questions as in a normal chat.
- **Check the source.** Click the number in an answer, and the clause opens beside it.
- **Choose a date.** The law changes. Pick a day, and the app uses the law in force on that day.
- **Come back later.** Your browser keeps your past questions. You do not need an account.
- **Rate answers** with 👍 or 👎.
- **Add laws.** An administrator can upload a new law and watch it being prepared.

The library holds three laws: Bộ luật Lao động 2019 (the Labour Code) and Luật Bảo hiểm xã hội 2014 and 2024 (the Social
Insurance Laws). Together they make 1,375 searchable pieces.

## Try it

You need [Docker](https://docs.docker.com/get-docker/), about 6 GB of memory and 7 GB of disk space, and a key for a
language model. Gemini and Groq both have free tiers.

1. Download the project and create your settings file:

   ```bash
   git clone https://github.com/HoangThanhMan/grounded-rag.git
   cd grounded-rag
   cp .env.example .env
   ```

2. Open `.env` in a text editor. Choose a language model, paste your key, and set an administrator key if you want to
   upload laws. Every setting is explained in the file.

3. Start the app:

   ```bash
   docker compose up --build -d
   ```

4. Open http://localhost:8080.

The first start takes a few minutes, because the app downloads its search models and reads the three laws. Without a key
for a language model you can still look around, but the answers are only samples.

## How it works

![The browser talks to nginx, which proxies /api to FastAPI. The RAG pipeline uses the local models, Qdrant and an LLM API; the indexer embeds law files into Qdrant; Postgres keeps history and documents](assets/architecture.svg)

Green marks one clause on its way from the law file to the citation, as the ribbon does in the app.

- **Every question** goes through the steps in the middle: understand it, search, keep the best clauses, write an answer,
  check its source.
- **The search runs on your own machine.** One model finds clauses with a similar meaning, and a second one sorts them.
- **The language model** only writes the answer. You choose which one: Gemini, Groq, or one on your own computer.

### Preparing a law

![A law is cut into one chunk per clause; each chunk keeps its law, chapter, article and dates](assets/clause-chunks.svg)

A law is cut where the law itself is divided: one piece per clause (*khoản*). Each piece keeps the name of its law, its
chapter and its date.

This matters. Điều 95 of the 2024 law pays 2,000,000 đồng for each child, but only to people with *voluntary* insurance.
Without its chapter, the clause would look like a right of every worker.

### Answering a question

![A question goes through hybrid search and a reranker that keeps 5 of 20 clauses. If no score reaches the floor the app says not found; otherwise the LLM streams an answer, shown only if its citation is valid](assets/question-flow.svg)

1. **Search** finds 20 clauses, by meaning and by exact words.
2. **Rerank** compares each one with the question and keeps the best 5.
3. **Relevant?** If none of them fits, the app stops here and says "not found". The language model is not even asked.
4. **Draft.** The language model gets the clauses that were found and is told to answer from them only.
5. **Cited?** If the answer does not point to one of those clauses, it is not accepted.

### When a model fails

![If the main model is unavailable a backup answers. If the answer cites nothing, a stronger model tries once more, and if that fails too the app says not found](assets/model-fallback.svg)

You can add two kinds of helpers:

- **A backup model** steps in when the main one is down or has reached its limit.
- **A stronger model** gets one try when the right clauses were found but the first answer did not cite any.

The app always tells you when another model wrote the answer.

<details>
<summary>See an example</summary>

The first model could not answer a question comparing the 2014 and 2024 laws, although the right clause had been found. The
app drops that draft and says that it is asking again:

![The first answer had no citation, so the app asks a stronger model](assets/cascade-retry.png)

The stronger model answers from Điều 85, khoản 2. It also says that it has no source for the 2014 rule, instead of guessing.
The line under the answer names the model and the reason:

![The stronger model's answer, citing Điều 85, khoản 2, with the model named under it](assets/cascade-answer.png)

</details>

## How well it works

The app was compared with a basic RAG that cuts the text into equal pieces and searches by meaning only. Both used the same
language model and the same 100 test questions: 60 the law answers, and 40 it does not.

| | Basic RAG | This app |
|---|--:|--:|
| Correct answers | 52 of 60 | 53 of 60 |
| Says "not found" when the law is silent | 38 of 40 | 36 of 40 |
| Says "not found" by mistake | 0 of 60 | 0 of 60 |
| Text the model has to read per question | 2,064 tokens | 986 tokens |
| Cost of 1,000 questions | about $0.60 | about $0.33 |
| Usual time per answer | 1.1 seconds | 9.4 seconds |

What this means:

- **The answers are equally good.** The differences in the first two rows are too small to mean anything. Three laws are a
  small library, and the language model already refuses well on its own.
- **The search is better.** The right clause comes first for 117 of 138 questions, against 101 for the basic version. Most of
  this comes from cutting the law by clause.
- **It costs about half**, because the model reads less.
- **It is slower**, because sorting the clauses runs on a laptop processor.
- **When it should refuse and does not**, it has quoted a real clause that does not fit the question. In these tests it did
  not invent a rule.

<details>
<summary>What each search step adds</summary>

Measured on 138 questions the law answers and 102 it does not:

| Search | Right clause comes first | Right clause in the best 5 | Stopped before asking the model, law silent |
|---|--:|--:|--:|
| Basic RAG | 101 | 133 | 0 |
| Cutting by clause | 113 | 133 | 0 |
| + search by exact words | 117 | 134 | 0 |
| + sorting the results | 117 | 138 | 0 |
| + stopping when nothing fits (this app) | 117 | 136 | 35 |

</details>

The [evaluation report](eval/README.md) explains the questions, the method and the uncertainty of these numbers.

## Built with

| Part | Technology |
|---|---|
| Website | React, Vite, nginx |
| Server | Python, FastAPI |
| Search | Qdrant, with the bge-m3 and bge-reranker-v2-m3 models |
| Conversations and documents | PostgreSQL |
| Language model | Gemini, Groq, Ollama, vLLM or any service that works like OpenAI's |

<details>
<summary>For developers</summary>

```bash
make install                     # everything the server and the website need
docker compose up -d qdrant      # the search database
make dev-api                     # the server on http://localhost:8000
make dev-web                     # the website on http://localhost:5173
make test                        # all tests
make lint                        # style and type checks
```

The tests need no key, no models and no network. While the server is running, http://localhost:8000/docs describes how
other programs can use it.

Before you put the app on the internet, add HTTPS in front of it, turn on secure cookies and set your own database password.
The comments in `.env.example` show how.

</details>

## Limitations

- **Three laws only.** The decrees and circulars that explain them in detail are not included.
- **The 2014 law is cited by article**, not by clause, because the clause numbers are missing from the source copy.
- **One date at a time.** It does not reliably compare an old law with a new one.
- **It does not follow references.** When a clause points to another clause, the app does not look that one up.
- **The stronger model was not part of the test** above.
- **About 9 seconds per answer** on a laptop.
- **Upload only laws you trust.** If a document contains hidden instructions, the model may follow them. It did in 3 of 8
  tests.
- **This is not legal advice.** Always compare the answer with the original text.

## Sources and license

The laws come from the official gazette (Công báo). The 2014 law comes from a third-party copy that was checked against the
gazette in places.

Some test questions are adapted from
[TVPL-Retrieval-VN](https://huggingface.co/datasets/GreenNode/TVPL-Retrieval-VN) (CC-BY-SA-4.0) and from the Zalo AI Legal
Text Retrieval dataset (MIT). The former remain under CC-BY-SA-4.0.

This repository has no license.
