# How the evaluation set was built and labelled

The numbers in the README are only as good as these labels. This file says
what is in [`questions.jsonl`](questions.jsonl), where the questions come
from, and the rules they were labelled by.

## Contents

325 questions over the three laws in `data/corpus/`:

| Split | answerable | out_of_scope | false_premise | near_miss | Total |
|---|---|---|---|---|---|
| `dev` | 42 | 6 | 6 | 6 | 60 |
| `test` | 138 | 34 | 34 | 34 | 240 |
| `hard` | 25 (see [README](README.md#hard-questions)) | | | | 25 |

The unanswerable types:

- **`out_of_scope`**: about another law (health insurance, income tax, traffic fines).
- **`false_premise`**: assumes a rule that does not exist.
- **`near_miss`**: on topic, with the right terms, but the law does not state
  the detail asked for. These are the questions models most often make up an
  answer to.

Tags: `colloquial` (45, everyday words instead of legal terms), `temporal`
(24, the answer depends on the date asked), `multi_part` (18, the gold needs
two or more clauses), `cross_law` (4) and `arithmetic` (1).

`eval.run` scores a fixed sample of the `test` split: 60 answerable and 40
unanswerable questions, drawn with seed 7. Questions are split by
`article_group`, so all questions whose gold sits in the same article are in
the same split. `dev` is held out for tuning. The answer checker once tuned on
it has since been removed. The first retrieval floor (0.30) was set before the
split existed, and a later sweep of it used the v1 questions, 26 of which are
in the test sample. The current one (0.02) was chosen on `dev` alone
([README](README.md#the-retrieval-floor)).

## Sources

| `source` | Count | Origin |
|---|---|---|
| `handwritten` | 165 | Written for this project, including every unanswerable question |
| `tvpl` | 93 | Real user questions from [TVPL-Retrieval-VN](https://huggingface.co/datasets/GreenNode/TVPL-Retrieval-VN) (CC-BY-SA-4.0), rewritten to the corpus |
| `chunk_generated` | 63 | Two candidate questions per clause from an LLM, each reviewed by hand |
| `zalo` | 4 | Ideas for `out_of_scope` questions from the Zalo AI Legal Text Retrieval dataset (MIT) |

The 93 TVPL questions are what is left of 197 candidates. A candidate was kept
only if its evidence matched a clause of the corpus word for word. The rest
were dropped as duplicates, as out of scope (civil servants, the armed
forces), as not answered directly by the law, or as too general.

## Format

One JSON object per line:

```json
{
  "id": "a001",
  "question": "...",
  "answerable": true,
  "gold_answer": "...",
  "gold_chunks": ["bo_luat_lao_dong_2019:Điều 35:1"],
  "type": "answerable",
  "tags": ["colloquial"],
  "article_group": "bo_luat_lao_dong_2019:Điều 35",
  "split": "test",
  "source": "tvpl",
  "source_id": "..."
}
```

- `gold_chunks` are refs: `<doc_id>:Điều <n>:<clause>`, or `<doc_id>:Điều <n>`
  for an article with no numbered clauses. The evaluation looks up their text
  in the corpus, so fixed-size chunks are scored on the same text
  ([`gold.py`](gold.py)).
- `article_group` names a group of articles linked by shared gold: two
  questions whose gold touches the same article land in the same group. The
  name is one article of the group, with `+n` for the n others.
- `temporal` questions carry `as_of`, the date they are asked on, and
  `temporal_pair`. A pair is one question asked before and after the 2024 law
  took effect on 1 July 2025, with two different answers.
- `scheme_trap` questions carry `trap_chunks`: clauses of another scheme,
  usually voluntary insurance, that read like the answer but do not apply.
  A trap clause must not share a 30-word run with a gold clause, because
  matching is on text.
- `relabelled_from` keeps the old id of a question whose label changed.

## Labelling rules

1. **One clause or a few.** Drop questions that many different clauses would
   answer, and questions that only repeat an article's title.
2. **Gold answer in the law's words**, one or two sentences, with every number
   it states.
3. **Gold chunks are enough to prove the answer.** If it takes two clauses,
   list both.
4. **Unanswerable questions are written by hand** and checked with a full-text
   search of the corpus.
5. **The law often rejects a false premise.** "How much is the fine for being
   late three times?" sounds unanswerable, but Điều 127, khoản 2 of the Labour
   Code forbids fining workers instead of disciplining them. The right answer
   rejects the premise and cites that clause. Such questions are labelled
   `answerable`, with the clause that rejects the premise as gold.
6. **A number the law leaves to the Government is not a near miss.** The
   corpus does answer "who decides" (for example "do Chính phủ quy định").
   Near misses ask for details the corpus is silent on: a deadline it does
   not set, or a relationship it does not list.
7. **A second pass, a day or more later.** Expect to correct 5–10% of labels.
   Zero corrections usually means the second pass was not careful.
8. **Labels do not change after results have been seen.** If a label turns out
   to be wrong, record the fix below and rerun every system.

## Luật Bảo hiểm xã hội 2014

The 2014 law is in the corpus so a question can be asked before and after the
2024 law. Validity is set per document, but the 2014 law was amended several
times. Temporal questions therefore rely only on articles that no later act
changed between 2016 and 2025: Điều 29, 32, 33, 34, 38, 41, 66 and 68. These
were checked word for word against the official gazette scan. The source copy
lost its clause numbers, so gold for this law is at article level.

## Change log

- **v1, 100 questions.** Two questions moved from unanswerable to
  `answerable` under rule 5: fines for lateness (Điều 127:2) and a cash deposit
  when signing a contract (Điều 17:2). Three `near_miss` questions about
  numbers the Government sets were replaced under rule 6.
- **Second pass over v1.** Done by an AI assistant, not by the original
  labeller: a second pair of eyes, but not a legal expert. 4 of 100 were
  corrected: u021 → a061 (Điều 40:2), u029 → a062 (Điều 127:2), u040 → a063
  (Điều 139:1), and a026 lost its `colloquial` tag.
- **v2, 300 questions.** The 100 v1 questions were kept with their ids and
  labels. Added: 93 TVPL questions, 10 temporal pairs (four reuse v1
  questions as their current-law half), 8 handwritten questions on the 2024
  law, and 83 handwritten unanswerable questions. Five draft unanswerable
  questions were replaced before entering the set because the law rejects
  their premise (Điều 103, 104 and 114 of the Labour Code; Điều 6:6 of the
  2024 Social Insurance Law; Điều 63:2 of the Labour Code).
- **Hard split, 15 questions.** Two candidate `scheme_trap` questions were
  dropped because their trap clause shared a 30-word run with the gold.
- **Ten more `scheme_trap` questions** (h019-h028), written to measure chunk
  context before any result on them was seen. Drafted by an AI assistant from
  the text of the law and reviewed by hand. Pairs of clauses that the two
  schemes word alike (pension rate, lump sum, survivor's lump sum) could not be
  used, for the same 30-word reason.

The scripts that assembled the set and checked every gold ref against the
corpus were part of an earlier research setup. They were removed in commit
`96f6804` and can be read in its parent.
