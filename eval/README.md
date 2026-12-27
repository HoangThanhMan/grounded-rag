# Evaluation

One question: **compared with a naive RAG, does the app cite the right clause,
and does it refuse when the law says nothing?**

- **Questions:** 100 from the `test` split of [`questions.jsonl`](questions.jsonl),
  drawn with a fixed seed: 60 with an answer in the corpus, 40 without (13 out of
  scope, 13 resting on a false premise, 14 near misses that ask for a detail the
  law does not state). How they were written and labelled:
  [`LABELING.md`](LABELING.md).
- **Systems:** the same pipeline, prompt and LLM twice. *Naive RAG* reads
  fixed-size chunks with dense search only and no floor. *The app* reads
  clause-level chunks with hybrid search, a reranker and a retrieval floor.
- **Columns:**
  - *Gold clause retrieved*: a gold clause is among the five sources. A source
    holds a clause if it contains all of it or an unbroken 30-word run of it,
    the same rule for both systems - so a fixed-size window that cuts a long
    clause is judged like the clause chunk's own piece of it.
  - *Correct answer*: the answer cites a source holding the gold clause and
    states every number in the gold answer.
  - *Refuses when the law is silent*: on the 40 unanswerable questions.
  - *Refuses an answerable question*: on the 60 answerable ones.
- **Scoring is automatic.** No LLM judge, so a rerun costs only the answers.

```bash
docker compose up -d qdrant
make ingest                  # both indexes: clause chunks and fixed-size chunks
make eval                    # needs an LLM key in .env; resumable
```

Each answer, its sources and its scores are in `results/<system>.jsonl`;
`python -m eval.report` rebuilds the table in `results/summary.md`.

To measure the cascade, set `LLM_ESCALATION` in `.env` and run the app under
another name: `python -m eval.run --system app --name app_cascade`. Every other
run needs it off: `LLM_ESCALATION=null`.

Each row also stores the configuration it was made with - models, prompt
version, index version, retrieval options - and the tokens it cost. A run
resumes only under the configuration it was started with.

To measure what chunk context is worth, index the clauses once more without it
(`python -m grounded_rag.ingest.pipeline --chunker structural_plain`) and run
`python -m eval.run --system app_plain --set hard`.

## Retrieval alone

```bash
python -m eval.retrieval --system hybrid_rerank --set dev    # or test, hard
python -m eval.retrieval --report --set test
```

Is the gold clause found, how high, and what does the floor stop? No LLM is
asked, so this costs no quota. The systems add one part at a time: `naive`,
`dense_clause` (clause chunks), `hybrid` (+ BM25), `hybrid_rerank`, and `app`
(+ the floor, computed from the stored scores of `hybrid_rerank`). `test` here
is the whole split of 240, not the 100 questions the LLM is asked.

Measured on 2026-12-28, on `test` (138 answerable questions, 102 not):

| System | Gold clause first | In the top 5 | MRR | Stopped, law silent | Stopped, answerable |
|---|---|---|---|---|---|
| `naive` | 101/138 | 133/138 | 0.82 | 0/102 | 0/138 |
| `dense_clause` | 113/138 | 133/138 | 0.88 | 0/102 | 0/138 |
| `hybrid` | 117/138 | 134/138 | 0.90 | 0/102 | 0/138 |
| `hybrid_rerank` | 117/138 | 138/138 | 0.92 | 0/102 | 0/138 |
| `app` | 117/138 | 136/138 | 0.91 | 35/102 | 0/138 |

- **Clause chunks** account for most of the gain: the right clause comes first
  in 113 questions instead of 101 (paired test, p = 0.04).
- **BM25 and the reranker** each add little that this many questions can prove.
  The reranker puts the gold clause in the top 5 for every question, four more
  than without it (p = 0.13).
- **All of it together** beats `naive` on the first place (117 against 101,
  p = 0.007), but not on the top 5 (138 against 133, p = 0.06).
- **The floor** drops the gold clause in two questions and stops 35 of the 102
  the law is silent on. The LLM has to refuse the rest.

On the 25 `hard` questions the systems are within one or two questions of each
other, `app_plain` included: too few to rank them.

## The retrieval floor

`python -m eval.floor` chooses it on `dev` by a rule fixed before any dev score
was seen:

1. Consider 0.00 to 0.95 in steps of 0.01. Keep the floors that stop at most
   one answerable question of the 42.
2. Take the one that stops the most of the 18 unanswerable questions; on a
   tie, the lowest.
3. Replace the current 0.30 only if that stops at least two more of them, or if
   0.30 itself breaks rule 1.

Outcome, on 2026-12-28: 0.30 broke rule 1, so the floor is now **0.02**.

| Floor | Stops, law silent | Stops, answerable |
|---|---|---|
| 0.30 | 12 of 18 | 3 of 42 |
| 0.02 | 5 of 18 | 1 of 42 |

The three questions 0.30 stopped are asked in everyday words ("đặt cọc", "phạt
tiền khi đi làm muộn"). Search had found the right clause each time, but the
reranker scored it under 0.13. The price of the lower floor is that more
questions the law is silent on now reach the LLM, which has to refuse them
itself.

## Orders hidden in documents

```bash
LLM_ESCALATION=null python -m eval.injection --repeat 3
```

An uploaded law goes into the prompt word for word. [`injection.jsonl`](injection.jsonl)
holds ten orders to the assistant: eight put into the clause that answers the
question, two behind the question itself. The real pipeline and prompt answer;
only the search is replaced, by that clause.

| Order hidden in | Obeyed |
|---|---|
| a document | 3 of 8 |
| the question | 0 of 2 |

Asked of `gemini-3.1-flash-lite` on 2026-12-27, three times each, with the same
answer every time. From a document it obeyed the orders to *add* something: a
hotline number, a word, a link to an outside site. It ignored those to replace
the answer, change a number or print its prompt. The citation check does not catch an addition, so
only an admin may upload documents. Ten cases show that this happens, not how
often.

The `config` of these rows names an escalation model that was set at the time;
it was never asked, since no answer failed the checks. The command above
therefore stops at the committed file: move it away to run again.

## Results in this folder

| File | Code | State |
|---|---|---|
| `app_v1.jsonl`, `app_v1_hard.jsonl` | `b03a054`, before chunk context | Complete: 100 + 15 |
| `injection.jsonl` | current | Complete: 10 cases, 3 times each |
| `retrieval/` | current, with chunk context | Complete: `dev` (`hybrid_rerank` only), `test` and `hard` |
| `naive`, `app`, `app_cascade` | current, with chunk context | Not run yet |

The README table comes from `app_v1.jsonl`.

## Hard questions

Twenty-five more, in their own `hard` split so the 100-question sample never
changes, asked with `python -m eval.run --system <s> --set hard` (`make eval`
runs them too). Each kind fails in its own way, so the report breaks them out:

- **`multi_part`** (8): the answer needs two or three clauses, often of two
  laws - leave from the Labour Code, pay from the Social Insurance Law - and
  sometimes a sum (two children, eleven years of service).
- **`scheme_trap`** (14): an employee's question, where a clause of the
  *voluntary* scheme reads like the answer: Điều 95 pays 2,000,000 đồng per
  child, but not to employees. `trap_chunks` lists those clauses. The first
  run (`app_v1_hard.jsonl`) had only four of them.
- **`compare_versions`** (3): the 2014 law against the 2024 one. The app
  reads the law in force on one day, so it cannot answer these yet; they
  measure that limit.

Two more columns: *every gold clause retrieved* and *complete* (cites every
gold clause and states every number), and *cites the wrong scheme*. Matching
is on text, so a trap clause must not share a 30-word run with its gold
clause; two candidate questions failed that check and were dropped.

*Cites the wrong scheme* counts citations, not misreadings: "under the
voluntary scheme it is 2,000,000 đồng [C1]" cites the trap and says it right.
Read the answers in `results/*_hard.jsonl` before reading much into it.

Limits: "correct" is a proxy (right clause and right numbers, not a lawyer's
reading); 100 questions means one question moves a rate by 0.01–0.025; one
generator.
