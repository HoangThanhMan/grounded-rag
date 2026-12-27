"""The results tables, from eval/results/<system>.jsonl and <system>_hard.jsonl:

python -m eval.report > eval/results/summary.md
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from math import comb, sqrt

from eval.run import RESULTS

LABELS = {
    "naive": "Naive RAG: fixed-size chunks, dense search, no floor",
    "app_v1": "This app before chunk context (index v1)",
    "app": "This app: clause chunks, hybrid search + rerank, floor",
    "app_floor30": "This app with the earlier floor, 0.30",
    "app_plain": "This app without chunk context",
    "app_cascade": "This app + a stronger model when the first answer fails the checks",
}
COLUMNS = {
    "hit_at_5": "Gold clause retrieved (top 5) ↑",
    "correct": "Correct answer ↑",
    "correct_refusal": "Refuses when the law is silent ↑",
    "false_refusal": "Refuses an answerable question ↓",
}


HARD_COLUMNS = {
    "hit_at_5": "A gold clause retrieved ↑",
    "all_gold_retrieved": "Every gold clause retrieved ↑",
    "correct": "Correct answer ↑",
    "complete": "Complete: cites every gold clause ↑",
    "cites_wrong_scheme": "Cites the wrong scheme ↓",
    "false_refusal": "Refuses ↓",
}


# asked of the same questions, so compared question by question
PAIRS = [("naive", "app"), ("app_floor30", "app"), ("app", "app_cascade")]
HARD_PAIRS = [*PAIRS, ("app_plain", "app")]


def interval(k: int, n: int) -> tuple[float, float]:
    """Wilson's 95% interval: how far the true rate may be from k/n."""
    if n == 0:
        return 0.0, 1.0
    z = 1.96
    centre = (k + z * z / 2) / (n + z * z)
    half = z * sqrt(k * (n - k) / n + z * z / 4) / (n + z * z)
    return max(0.0, centre - half), min(1.0, centre + half)


def paired(a: list[dict], b: list[dict], column: str) -> tuple[int, int, int, float]:
    """(questions both systems answered, only a true, only b true, p) - McNemar's
    exact test, two-sided. Only the questions they disagree on tell them apart."""
    other = {r["id"]: r.get(column) for r in b}
    both = [
        (r[column], other[r["id"]])
        for r in a
        if r.get(column) is not None and other.get(r["id"]) is not None
    ]
    only_a = sum(bool(x and not y) for x, y in both)
    only_b = sum(bool(y and not x) for x, y in both)
    n = only_a + only_b
    p = min(1.0, 2 * sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n)
    return len(both), only_a, only_b, p


def comparisons(
    results: dict[str, list[dict]], pairs: Sequence[tuple[str, str]], columns: Sequence[str]
) -> list[str]:
    lines = []
    for a, b in pairs:
        if a not in results or b not in results:
            continue
        for column in columns:
            shared, only_a, only_b, p = paired(results[a], results[b], column)
            if shared:
                shown = f"{p:.2f}" if p >= 0.1 else f"{p:.2g}"
                lines.append(
                    f"{a} vs {b}, {column}: only {a} {only_a}, only {b} {only_b} "
                    f"of {shared} shared, p = {shown}"
                )
    return lines


def token_use(results: dict[str, list[dict]]) -> list[str]:
    """What a question costs, over the questions the provider reported."""
    lines = []
    for system, rows in results.items():
        rows = [r for r in rows if "llm_calls" in r]  # older runs did not record it
        known = [r for r in rows if r["prompt_tokens"] is not None]
        if not known:
            continue
        tokens_in = sum(r["prompt_tokens"] for r in known) / len(known)
        tokens_out = sum(r["completion_tokens"] for r in known) / len(known)
        calls = sum(r["llm_calls"] for r in rows) / len(rows)
        missing = len(rows) - len(known)
        lines.append(
            f"{system}: {tokens_in:.0f} tokens in, {tokens_out:.0f} out, "
            f"{calls:.2f} calls per question"
            + (f" ({missing} of {len(rows)} not reported)" if missing else "")
        )
    return lines


def rate(rows: list[dict], column: str) -> str:
    values = [r[column] for r in rows if r.get(column) is not None]
    if not values:
        return "–"
    hits = sum(bool(v) for v in values)
    low, high = interval(hits, len(values))
    return f"{hits / len(values):.2f} ({hits}/{len(values)}, {low:.0%}–{high:.0%})".replace(
        "%–", "–"
    )


def table(results: dict[str, list[dict]]) -> str:
    lines = [
        "| System | " + " | ".join(COLUMNS.values()) + " |",
        "|---|" + "---|" * len(COLUMNS),
    ]
    for system, rows in results.items():
        cells = " | ".join(rate(rows, c) for c in COLUMNS)
        lines.append(f"| {LABELS.get(system, system)} | {cells} |")
    return "\n".join(lines)


def escalations(results: dict[str, list[dict]]) -> list[str]:
    """For each run that asked a stronger model at all: how often, and which."""
    lines = []
    for system, rows in results.items():
        redone = [r for r in rows if r.get("escalated")]
        if redone:
            models = ", ".join(sorted({r["model"] for r in redone}))
            lines.append(f"{system}: {len(redone)}/{len(rows)} answers redone by {models}")
    return lines


def hard_table(results: dict[str, list[dict]]) -> str:
    """One row per system and kind of hard question: each kind fails differently."""
    lines = [
        "| System | Kind (n) | " + " | ".join(HARD_COLUMNS.values()) + " |",
        "|---|---|" + "---|" * len(HARD_COLUMNS),
    ]
    for system, rows in results.items():
        for kind in sorted({r["type"] for r in rows}):
            group = [r for r in rows if r["type"] == kind]
            cells = " | ".join(rate(group, c) for c in HARD_COLUMNS)
            lines.append(f"| {system} | {kind} ({len(group)}) | {cells} |")
    return "\n".join(lines)


def _load(suffix: str = "") -> dict[str, list[dict]]:
    results = {}
    for system in LABELS:
        path = RESULTS / f"{system}{suffix}.jsonl"
        if path.exists():
            results[system] = [json.loads(line) for line in path.read_text().splitlines() if line]
    return results


def main() -> None:
    results = _load()
    print(table(results))
    sizes = {s: len(rows) for s, rows in results.items()}
    if any(n < 100 for n in sizes.values()):
        print(f"\nIncomplete run: {sizes} of 100 questions answered.")
    for line in [
        *escalations(results),
        *comparisons(results, PAIRS, list(COLUMNS)),
        *token_use(results),
    ]:
        print(f"\n{line}")
    if hard := _load("_hard"):
        print("\n### Hard questions\n")
        print(hard_table(hard))
        for line in [
            *escalations(hard),
            *comparisons(hard, HARD_PAIRS, list(HARD_COLUMNS)),
            *token_use(hard),
        ]:
            print(f"\n{line}")


if __name__ == "__main__":
    main()
