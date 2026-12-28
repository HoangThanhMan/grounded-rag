"""Retrieval alone: is the gold clause found, how high, and what does the floor
stop? No LLM is asked, so a run costs no quota and gives the same answer twice.

    python -m eval.retrieval --system hybrid_rerank --set dev
    python -m eval.retrieval --report --set test

Hits are stored with their scores and before any floor, so the ablation table
and the choice of the floor (eval/floor.py) are read from the files: neither
loads a model again. `app` is therefore not a run of its own - it is
`hybrid_rerank` with the floor applied.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from eval.gold import gold_text, matches
from eval.run import AS_OF, CORPUS, DATASET, RESULTS, SYSTEMS, check_resumable, run_config
from grounded_rag.config import settings
from grounded_rag.retrieval.search import search

RUNS = [s for s in SYSTEMS if s != "app"]
# what decides a hit; the LLM settings in run_config do not
CONFIG_KEYS = ("options", "embedding_model", "reranker_model", "index_version")
COLUMNS = {
    "hit_at_1": "Gold clause first ↑",
    "hit_at_5": "In the top 5 ↑",
    "mrr": "MRR ↑",
    "all_gold": "Every gold clause ↑",
    "blocked_unanswerable": "Stopped, law silent ↑",
    "blocked_answerable": "Stopped, answerable ↓",
}


def record(
    system: str, cases: list[dict[str, Any]], out: Path, as_of: date, gold: dict[str, str]
) -> int:
    """Searches for every case not already in `out`; returns how many it added."""
    options = SYSTEMS[system].model_copy(update={"min_score": None})
    config = {k: v for k, v in run_config(options).items() if k in CONFIG_KEYS}
    check_resumable(out, config)
    done = set()
    if out.exists():
        done = {json.loads(line)["id"] for line in out.read_text().splitlines() if line}
    out.parent.mkdir(parents=True, exist_ok=True)
    added = 0
    for case in cases:
        if case["id"] in done:
            continue
        on = date.fromisoformat(case["as_of"]) if case.get("as_of") else as_of
        refs = case["gold_chunks"]
        row = {
            "id": case["id"],
            "type": case["type"],
            "answerable": case["answerable"],
            "as_of": on.isoformat(),
            "gold": refs,
            "hits": [
                {"ref": c.ref, "score": s, "gold": [r for r in refs if matches(c, r, gold)]}
                for c, s in search(case["question"], options, on)
            ],
            "config": config,
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        added += 1
        print(f"[{system}] {case['id']} {len(row['hits'])} hits", flush=True)
    return added


def metrics(rows: list[dict[str, Any]], floor: float | None = None) -> dict[str, Any]:
    """Counts as (hits, questions). A question that found nothing stays in the
    denominator: it is a miss, and - as in the pipeline - a refusal."""
    kept = [(r, [h for h in r["hits"] if floor is None or h["score"] >= floor][:5]) for r in rows]
    asked = [(r, hits) for r, hits in kept if r["answerable"]]
    silent = [hits for r, hits in kept if not r["answerable"]]
    ranks = [next((i for i, h in enumerate(hits, 1) if h["gold"]), None) for _, hits in asked]
    n = len(asked)
    return {
        "hit_at_1": (sum(r == 1 for r in ranks), n),
        "hit_at_5": (sum(r is not None for r in ranks), n),
        "mrr": sum(1 / r for r in ranks if r) / n if n else 0.0,
        "all_gold": (sum(set(r["gold"]) == _held(hits) for r, hits in asked), n),
        "blocked_answerable": (sum(not hits for _, hits in asked), n),
        "blocked_unanswerable": (sum(not hits for hits in silent), len(silent)),
    }


def _held(hits: list[dict[str, Any]]) -> set[str]:
    return {ref for h in hits for ref in h["gold"]}


def table(runs: dict[str, list[dict[str, Any]]], floor: float) -> str:
    """One row per part added. The floor only means something on the reranker's
    scale, so it is applied to the reranked runs alone."""
    lines = ["| System | " + " | ".join(COLUMNS.values()) + " |", "|---|" + "---|" * len(COLUMNS)]
    for system, rows in runs.items():
        lines.append(_row(system, metrics(rows, floor if system == "app_plain" else None)))
        if system == "hybrid_rerank":
            lines.append(_row("app", metrics(rows, floor)))
    return "\n".join(lines)


def _row(system: str, m: dict[str, Any]) -> str:
    cells = [f"{m[c]:.2f}" if c == "mrr" else "{}/{}".format(*m[c]) for c in COLUMNS]
    return f"| {system} | " + " | ".join(cells) + " |"


def path_of(system: str, question_set: str) -> Path:
    return RESULTS / "retrieval" / f"{system}_{question_set}.jsonl"


def load(system: str, question_set: str) -> list[dict[str, Any]]:
    path = path_of(system, question_set)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> None:
    ap = argparse.ArgumentParser()
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--system", choices=RUNS)
    what.add_argument("--report", action="store_true", help="the table, from the stored runs")
    # test: the whole split, not the 100 questions the LLM is asked
    ap.add_argument("--set", dest="question_set", choices=["dev", "test", "hard"], required=True)
    args = ap.parse_args()

    if args.report:
        runs = {s: rows for s in RUNS if (rows := load(s, args.question_set))}
        print(table(runs, settings.retrieval_min_score))
        print("\nQuestions:", {s: len(rows) for s, rows in runs.items()})
        return
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
    cases = sorted((r for r in rows if r["split"] == args.question_set), key=lambda r: r["id"])
    out = path_of(args.system, args.question_set)
    added = record(args.system, cases, out, AS_OF, gold_text(CORPUS))
    print(f"[{args.system}] {added} new, {len(cases)} in the set -> {out}")


if __name__ == "__main__":
    main()
