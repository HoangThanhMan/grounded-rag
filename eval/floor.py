"""Chooses the retrieval floor on the dev split, by a rule fixed before any
score was seen (README.md, "The retrieval floor"):

    python -m eval.retrieval --system hybrid_rerank --set dev
    python -m eval.floor
"""

from __future__ import annotations

from typing import Any

from eval.retrieval import load, metrics
from grounded_rag.config import settings

FLOORS = [i / 100 for i in range(96)]  # 0.00 .. 0.95
MAX_BLOCKED_ANSWERABLE = 1  # of the 42 on dev
# 18 unanswerable questions on dev: one of them is noise, not a reason to change
MIN_GAIN = 2


def choose(rows: list[dict[str, Any]], current: float = 0.30) -> float:
    def blocked(floor: float) -> tuple[int, int]:
        m = metrics(rows, floor)
        return m["blocked_answerable"][0], m["blocked_unanswerable"][0]

    allowed = [f for f in FLOORS if blocked(f)[0] <= MAX_BLOCKED_ANSWERABLE]
    now_wrong, now_right = blocked(current)
    if not allowed:  # even no floor finds nothing for two questions
        return current
    best = max(allowed, key=lambda f: (blocked(f)[1], -f))
    if now_wrong <= MAX_BLOCKED_ANSWERABLE and blocked(best)[1] - now_right < MIN_GAIN:
        return current
    return best


def main() -> None:
    rows = load("hybrid_rerank", "dev")
    if not rows:
        raise SystemExit("run python -m eval.retrieval --system hybrid_rerank --set dev first")
    print("| Floor | Stopped, law silent ↑ | Stopped, answerable ↓ | Gold in the top 5 ↑ |")
    print("|---|---|---|---|")
    for floor in FLOORS[::5]:
        m = metrics(rows, floor)
        cells = [m["blocked_unanswerable"], m["blocked_answerable"], m["hit_at_5"]]
        print(f"| {floor:.2f} | " + " | ".join("{}/{}".format(*c) for c in cells) + " |")
    current = settings.retrieval_min_score
    print(
        f"\nChosen: {choose(rows, current):.2f} (now {current:.2f}), on {len(rows)} dev questions"
    )


if __name__ == "__main__":
    main()
