| System | Gold clause retrieved (top 5) ↑ | Correct answer ↑ | Refuses when the law is silent ↑ | Refuses an answerable question ↓ |
|---|---|---|---|---|
| Naive RAG: fixed-size chunks, dense search, no floor | 0.97 (58/60, 89–99%) | 0.87 (52/60, 76–93%) | 0.95 (38/40, 83–99%) | 0.00 (0/60, 0–6%) |
| This app before chunk context (index v1) | 0.98 (59/60, 91–100%) | 0.85 (51/60, 74–92%) | 0.95 (38/40, 83–99%) | 0.02 (1/60, 0–9%) |
| This app: clause chunks, hybrid search + rerank, floor | 1.00 (60/60, 94–100%) | 0.88 (53/60, 78–94%) | 0.90 (36/40, 77–96%) | 0.00 (0/60, 0–6%) |
| This app with the earlier floor, 0.30 | 0.98 (59/60, 91–100%) | 0.85 (51/60, 74–92%) | 0.97 (39/40, 87–100%) | 0.02 (1/60, 0–9%) |

naive vs app, hit_at_5: only naive 0, only app 2 of 60 shared, p = 0.50

naive vs app, correct: only naive 2, only app 3 of 60 shared, p = 1.00

naive vs app, correct_refusal: only naive 2, only app 0 of 40 shared, p = 0.50

naive vs app, false_refusal: only naive 0, only app 0 of 60 shared, p = 1.00

app_floor30 vs app, hit_at_5: only app_floor30 0, only app 1 of 60 shared, p = 1.00

app_floor30 vs app, correct: only app_floor30 0, only app 2 of 60 shared, p = 0.50

app_floor30 vs app, correct_refusal: only app_floor30 3, only app 0 of 40 shared, p = 0.25

app_floor30 vs app, false_refusal: only app_floor30 1, only app 0 of 60 shared, p = 1.00

naive: 2064 tokens in, 54 out, 1.00 calls per question

app: 986 tokens in, 58 out, 0.86 calls per question

app_floor30: 754 tokens in, 52 out, 0.75 calls per question

### Hard questions

| System | Kind (n) | A gold clause retrieved ↑ | Every gold clause retrieved ↑ | Correct answer ↑ | Complete: cites every gold clause ↑ | Cites the wrong scheme ↓ | Refuses ↓ |
|---|---|---|---|---|---|---|---|
| naive | compare_versions (3) | 1.00 (3/3, 44–100%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | – | 1.00 (3/3, 44–100%) |
| naive | multi_part (8) | 1.00 (8/8, 68–100%) | 0.88 (7/8, 53–98%) | 0.75 (6/8, 41–93%) | 0.62 (5/8, 31–86%) | – | 0.00 (0/8, 0–32%) |
| naive | scheme_trap (14) | 0.86 (12/14, 60–96%) | 0.86 (12/14, 60–96%) | 0.79 (11/14, 52–92%) | 0.79 (11/14, 52–92%) | 0.14 (2/14, 4–40%) | 0.07 (1/14, 1–31%) |
| app_v1 | compare_versions (3) | 0.33 (1/3, 6–79%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | – | 1.00 (3/3, 44–100%) |
| app_v1 | multi_part (8) | 1.00 (8/8, 68–100%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | – | 0.12 (1/8, 2–47%) |
| app_v1 | scheme_trap (4) | 1.00 (4/4, 51–100%) | 0.75 (3/4, 30–95%) | 0.50 (2/4, 15–85%) | 0.50 (2/4, 15–85%) | 0.25 (1/4, 5–70%) | 0.00 (0/4, 0–49%) |
| app | compare_versions (3) | 1.00 (3/3, 44–100%) | 0.00 (0/3, 0–56%) | 0.33 (1/3, 6–79%) | 0.00 (0/3, 0–56%) | – | 0.67 (2/3, 21–94%) |
| app | multi_part (8) | 1.00 (8/8, 68–100%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | – | 0.12 (1/8, 2–47%) |
| app | scheme_trap (14) | 0.93 (13/14, 69–99%) | 0.86 (12/14, 60–96%) | 0.79 (11/14, 52–92%) | 0.79 (11/14, 52–92%) | 0.07 (1/14, 1–31%) | 0.14 (2/14, 4–40%) |
| app_plain | compare_versions (3) | 0.33 (1/3, 6–79%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | 0.00 (0/3, 0–56%) | – | 1.00 (3/3, 44–100%) |
| app_plain | multi_part (8) | 1.00 (8/8, 68–100%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | 0.75 (6/8, 41–93%) | – | 0.12 (1/8, 2–47%) |
| app_plain | scheme_trap (14) | 1.00 (14/14, 78–100%) | 0.93 (13/14, 69–99%) | 0.86 (12/14, 60–96%) | 0.86 (12/14, 60–96%) | 0.14 (2/14, 4–40%) | 0.00 (0/14, 0–22%) |

naive vs app, hit_at_5: only naive 0, only app 1 of 25 shared, p = 1.00

naive vs app, all_gold_retrieved: only naive 3, only app 2 of 25 shared, p = 1.00

naive vs app, correct: only naive 3, only app 4 of 25 shared, p = 1.00

naive vs app, complete: only naive 3, only app 4 of 25 shared, p = 1.00

naive vs app, cites_wrong_scheme: only naive 2, only app 1 of 14 shared, p = 1.00

naive vs app, false_refusal: only naive 2, only app 3 of 25 shared, p = 1.00

app_plain vs app, hit_at_5: only app_plain 1, only app 2 of 25 shared, p = 1.00

app_plain vs app, all_gold_retrieved: only app_plain 1, only app 0 of 25 shared, p = 1.00

app_plain vs app, correct: only app_plain 2, only app 2 of 25 shared, p = 1.00

app_plain vs app, complete: only app_plain 2, only app 1 of 25 shared, p = 1.00

app_plain vs app, cites_wrong_scheme: only app_plain 1, only app 0 of 14 shared, p = 1.00

app_plain vs app, false_refusal: only app_plain 1, only app 2 of 25 shared, p = 1.00

naive: 2139 tokens in, 75 out, 1.00 calls per question

app: 1397 tokens in, 75 out, 1.00 calls per question

app_plain: 1252 tokens in, 71 out, 1.00 calls per question
