"""The one evaluation: which questions it asks, and how an answer is scored."""

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest

from eval.gold import gold_text
from eval.run import run, score, select_cases
from grounded_rag.ingest.loaders import load_file
from grounded_rag.ingest.pipeline import ingest_file
from grounded_rag.types import Answer, AnswerStatus, Chunk, RetrievedChunk

SAMPLE = Path("data/sample_corpus")
GOLD = gold_text(SAMPLE)
DATASET = [json.loads(line) for line in Path("eval/questions.jsonl").read_text().splitlines()]

NOTICE_CASE = {
    "id": "t1",
    "question": "Nghỉ việc phải báo trước bao nhiêu ngày?",
    "answerable": True,
    "gold_answer": "Ít nhất 45 ngày.",
    "gold_chunks": ["bo_luat_lao_dong_2019:Điều 35:1"],
    "type": "answerable",
}
UNANSWERABLE = {
    "id": "t2",
    "question": "Thuế thu nhập cá nhân?",
    "answerable": False,
    "gold_answer": None,
    "gold_chunks": [],
    "type": "unanswerable_out_of_scope",
}


def _answer(text: str, cited_ref: str, status=AnswerStatus.ANSWERED) -> Answer:
    article, clause = cited_ref.split(":")[1:]
    chunk = Chunk(
        chunk_id="x",
        doc_id="bo_luat_lao_dong_2019",
        text=GOLD.get(cited_ref, "..."),
        article=article,
        clause=f"Khoản {clause}",
    )
    src = RetrievedChunk(chunk=chunk, score=0.9, label="C1")
    citations = ["C1"] if status is AnswerStatus.ANSWERED else []
    return Answer(answer=text, status=status, sources=[src], citations=citations)


def test_select_cases_is_stratified_and_stable():
    cases = select_cases(DATASET)
    assert len(cases) == 100
    types = [c["type"] for c in cases]
    assert types.count("answerable") == 60
    assert types.count("unanswerable_out_of_scope") == 13
    assert types.count("unanswerable_false_premise") == 13
    assert types.count("unanswerable_near_miss") == 14
    assert all(c["split"] == "test" for c in cases)
    assert [c["id"] for c in select_cases(DATASET)] == [c["id"] for c in cases]


def test_score_correct_needs_the_gold_clause_and_the_numbers():
    right = _answer("Ít nhất 45 ngày [C1].", "bo_luat_lao_dong_2019:Điều 35:1")
    wrong_clause = _answer("Ít nhất 45 ngày [C1].", "bo_luat_lao_dong_2019:Điều 105:1")
    wrong_number = _answer("Ít nhất 30 ngày [C1].", "bo_luat_lao_dong_2019:Điều 35:1")
    assert score(NOTICE_CASE, right, GOLD)["correct"] is True
    assert score(NOTICE_CASE, wrong_clause, GOLD)["correct"] is False
    assert score(NOTICE_CASE, wrong_number, GOLD)["correct"] is False
    assert score(NOTICE_CASE, right, GOLD)["hit_at_5"] is True
    assert score(NOTICE_CASE, wrong_clause, GOLD)["hit_at_5"] is False


def test_refusal_scores():
    refused = _answer(
        "Không tìm thấy thông tin này trong tài liệu.",
        "bo_luat_lao_dong_2019:Điều 35:1",
        AnswerStatus.ABSTAINED,
    )
    on_answerable = score(NOTICE_CASE, refused, GOLD)
    assert (on_answerable["false_refusal"], on_answerable["correct"]) == (True, False)
    assert on_answerable["correct_refusal"] is None
    on_unanswerable = score(UNANSWERABLE, refused, GOLD)
    assert on_unanswerable == {
        "hit_at_5": None,
        "correct": None,
        "false_refusal": None,
        "correct_refusal": True,
        "all_gold_retrieved": None,
        "complete": None,
        "cites_wrong_scheme": None,
    }


def _cited(text: str, *refs: str) -> Answer:
    """An answer citing one source per ref, C1, C2, ... in order."""
    sources = []
    for i, ref in enumerate(refs):
        article, clause = ref.split(":")[1:]
        chunk = Chunk(
            chunk_id=f"x{i}",
            doc_id="bo_luat_lao_dong_2019",
            text=GOLD[ref],
            article=article,
            clause=f"Khoản {clause}",
        )
        sources.append(RetrievedChunk(chunk=chunk, score=0.9, label=f"C{i + 1}"))
    return Answer(
        answer=text,
        status=AnswerStatus.ANSWERED,
        sources=sources,
        citations=[s.label for s in sources],
    )


BOTH_SIDES = {
    "id": "h1",
    "question": "Nghỉ việc báo trước bao lâu, và được nghỉ phép năm bao nhiêu ngày?",
    "answerable": True,
    "gold_answer": "Ít nhất 45 ngày; 12 ngày phép năm.",
    "gold_chunks": ["bo_luat_lao_dong_2019:Điều 35:1", "bo_luat_lao_dong_2019:Điều 113:1"],
    "type": "multi_part",
}


def test_a_complete_answer_cites_every_gold_clause():
    half = _cited("Ít nhất 45 ngày, 12 ngày phép [C1].", "bo_luat_lao_dong_2019:Điều 35:1")
    whole = _cited(
        "Ít nhất 45 ngày [C1], 12 ngày phép [C2].",
        "bo_luat_lao_dong_2019:Điều 35:1",
        "bo_luat_lao_dong_2019:Điều 113:1",
    )
    assert score(BOTH_SIDES, half, GOLD)["correct"] is True  # one gold clause is enough
    assert score(BOTH_SIDES, half, GOLD)["complete"] is False
    assert score(BOTH_SIDES, half, GOLD)["all_gold_retrieved"] is False
    assert score(BOTH_SIDES, whole, GOLD)["complete"] is True
    assert score(BOTH_SIDES, whole, GOLD)["all_gold_retrieved"] is True


def test_citing_a_clause_of_the_wrong_scheme_is_counted():
    trap = {
        **NOTICE_CASE,
        "type": "scheme_trap",
        "trap_chunks": ["bo_luat_lao_dong_2019:Điều 105:1"],
    }
    fell = _cited(
        "Ít nhất 45 ngày [C1][C2].",
        "bo_luat_lao_dong_2019:Điều 35:1",
        "bo_luat_lao_dong_2019:Điều 105:1",
    )
    kept_clear = _cited("Ít nhất 45 ngày [C1].", "bo_luat_lao_dong_2019:Điều 35:1")
    assert score(trap, fell, GOLD)["cites_wrong_scheme"] is True
    assert score(trap, kept_clear, GOLD)["cites_wrong_scheme"] is False
    assert score(NOTICE_CASE, kept_clear, GOLD)["cites_wrong_scheme"] is None


def test_the_hard_set_is_asked_whole_and_apart_from_the_sample():
    hard = select_cases(DATASET, "hard")
    assert {c["split"] for c in hard} == {"hard"}
    assert {c["type"] for c in hard} == {"multi_part", "scheme_trap", "compare_versions"}
    assert all(c["answerable"] for c in hard)
    assert len(hard) == sum(r["split"] == "hard" for r in DATASET)


VERIFIED_2014 = {f"Điều {n}" for n in (29, 32, 33, 34, 38, 41, 66, 68)}


def test_every_hard_case_points_at_clauses_the_corpus_has():
    gold = gold_text(Path("data/corpus"))
    for case in select_cases(DATASET, "hard"):
        for ref in case["gold_chunks"] + case.get("trap_chunks", []):
            assert ref in gold, f"{case['id']}: no clause {ref}"
        if case["type"] == "scheme_trap":
            assert case["trap_chunks"], case["id"]
        # of the 2014 law, only articles never amended before 2025 (LABELING.md)
        for ref in case["gold_chunks"]:
            if ref.startswith("luat_bao_hiem_xa_hoi_2014:"):
                assert ref.split(":")[1] in VERIFIED_2014, f"{case['id']}: {ref} was amended"
        # matching reads text: a trap worded like a gold clause would score as both
        from eval.gold import covers

        for trap in case.get("trap_chunks", []):
            for ref in case["gold_chunks"]:
                assert not covers(gold[trap], gold[ref]), f"{case['id']}: {trap} reads as {ref}"
                assert not covers(gold[ref], gold[trap]), f"{case['id']}: {ref} reads as {trap}"


def test_run_resumes(tmp_path):
    path = SAMPLE / "bo_luat_lao_dong_2019.md"
    ingest_file(path, "bo_luat_lao_dong_2019", load_file(path).meta)
    cases = [NOTICE_CASE, UNANSWERABLE, {**NOTICE_CASE, "id": "t3"}]
    out = tmp_path / "app.jsonl"
    asyncio.run(run("app", cases[:2], out, date(2026, 10, 28), GOLD))
    asyncio.run(run("app", cases, out, date(2026, 10, 28), GOLD))
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["id"] for r in rows] == ["t1", "t2", "t3"]
    assert {"status", "answer", "sources", "correct", "hit_at_5", "model", "escalated"} <= rows[
        0
    ].keys()


def test_report_counts_each_column_over_its_own_questions():
    from eval.report import table

    rows = {
        "naive": [
            {"hit_at_5": True, "correct": True, "false_refusal": False, "correct_refusal": None},
            {"hit_at_5": False, "correct": False, "false_refusal": True, "correct_refusal": None},
            {"hit_at_5": None, "correct": None, "false_refusal": None, "correct_refusal": False},
        ],
        "app": [
            {"hit_at_5": True, "correct": True, "false_refusal": False, "correct_refusal": None},
            {"hit_at_5": True, "correct": True, "false_refusal": False, "correct_refusal": None},
            {"hit_at_5": None, "correct": None, "false_refusal": None, "correct_refusal": True},
        ],
    }
    out = table(rows)
    assert "0.50 (1/2, " in out  # naive hit@5 and correct
    assert "1.00 (2/2, " in out  # app hit@5 and correct
    assert "0.00 (0/1, " in out  # naive correct refusal
    assert out.count("\n|") == 3  # header rule + two systems


def test_the_report_says_how_often_a_stronger_model_was_asked():
    from eval.report import escalations

    rows = {
        "app": [{"escalated": False, "model": "cheap"}],
        "app_cascade": [
            {"escalated": True, "model": "strong"},
            {"escalated": False, "model": "cheap"},
        ],
    }
    assert escalations(rows) == ["app_cascade: 1/2 answers redone by strong"]


def test_the_hard_report_breaks_results_down_by_kind():
    from eval.report import hard_table

    rows = {
        "app": [
            {
                "type": "multi_part",
                "hit_at_5": True,
                "all_gold_retrieved": False,
                "correct": True,
                "complete": False,
                "false_refusal": False,
                "cites_wrong_scheme": None,
            },
            {
                "type": "scheme_trap",
                "hit_at_5": True,
                "all_gold_retrieved": True,
                "correct": True,
                "complete": True,
                "false_refusal": False,
                "cites_wrong_scheme": True,
            },
        ]
    }
    out = hard_table(rows)
    assert "multi_part (1)" in out and "scheme_trap (1)" in out
    assert "1.00 (1/1, " in out and "0.00 (0/1, " in out
    assert "–" in out  # no trap in the multi-part row


def test_a_window_that_holds_part_of_a_long_clause_matches_it():
    """Matching is on text for both systems: a fixed-size window that holds a
    long run of a clause counts like the clause chunk's own piece does."""
    from eval.gold import RUN_WORDS, covers

    clause = " ".join(f"tu{i}" for i in range(200))
    window = "phần đầu " + " ".join(f"tu{i}" for i in range(150, 150 + RUN_WORDS)) + " phần sau"
    assert covers(window, clause)
    short_overlap = " ".join(f"tu{i}" for i in range(10))
    assert not covers(short_overlap, clause)


def test_matching_ignores_the_ref_and_reads_the_text():
    from eval.gold import matches

    wrong_text = Chunk(
        chunk_id="x",
        doc_id="bo_luat_lao_dong_2019",
        text="Điều 35\nkhác hẳn",
        article="Điều 35",
        clause="Khoản 1",
    )
    assert not matches(wrong_text, "bo_luat_lao_dong_2019:Điều 35:1", GOLD)


def _index_sample() -> None:
    path = SAMPLE / "bo_luat_lao_dong_2019.md"
    ingest_file(path, "bo_luat_lao_dong_2019", load_file(path).meta)


def _run(cases, out) -> list[dict]:
    asyncio.run(run("app", cases, out, date(2026, 10, 28), GOLD))
    return [json.loads(line) for line in out.read_text().splitlines()]


def test_every_row_says_what_it_cost_and_how_it_was_made(tmp_path):
    from eval.run import run_config
    from grounded_rag.config import RetrievalOptions

    _index_sample()
    row = _run([NOTICE_CASE], tmp_path / "app.jsonl")[0]
    assert row["config"] == run_config(RetrievalOptions())
    assert row["llm_calls"] == 1
    assert row["prompt_tokens"] > 0 and row["completion_tokens"] > 0


def test_a_run_does_not_resume_under_another_configuration(tmp_path, monkeypatch):
    """The .env changes between two sittings; half a file from each model
    would be a number about neither."""
    from grounded_rag.config import settings

    _index_sample()
    out = tmp_path / "app.jsonl"
    _run([NOTICE_CASE], out)
    monkeypatch.setattr(settings, "llm_model", "another-model")
    with pytest.raises(SystemExit, match="another-model"):
        _run([NOTICE_CASE, UNANSWERABLE], out)
    assert len(out.read_text().splitlines()) == 1


def test_rows_without_a_configuration_are_not_resumed(tmp_path):
    out = tmp_path / "app.jsonl"
    out.write_text(json.dumps({"id": "t1"}) + "\n")
    with pytest.raises(SystemExit, match="--name"):
        _run([UNANSWERABLE], out)


def test_the_configuration_names_the_models_but_holds_no_key(monkeypatch):
    from eval.run import run_config
    from grounded_rag.config import LLMEndpoint, RetrievalOptions, settings

    monkeypatch.setattr(settings, "llm_api_key", "secret-1")
    strong = LLMEndpoint(base_url="https://g/v1", model="strong", api_key="secret-2")
    monkeypatch.setattr(settings, "llm_escalation", strong)
    monkeypatch.setattr(settings, "llm_fallbacks", [strong])
    config = run_config(RetrievalOptions())
    assert (config["escalation"], config["fallbacks"]) == ("strong", ["strong"])
    assert "secret" not in json.dumps(config)


def test_a_run_with_the_cascade_on_needs_its_own_name(monkeypatch):
    from eval import run as runner
    from grounded_rag.config import LLMEndpoint, settings

    strong = LLMEndpoint(base_url="https://g/v1", model="strong")
    monkeypatch.setattr(settings, "llm_escalation", strong)
    monkeypatch.setattr("sys.argv", ["eval.run", "--system", "app"])
    monkeypatch.setattr(runner, "run", lambda *a: pytest.fail("the run was started"))
    with pytest.raises(SystemExit, match="LLM_ESCALATION"):
        runner.main()


def test_a_cascade_run_stops_when_the_stronger_model_does_not_answer(tmp_path, monkeypatch):
    """The app then keeps the first refusal, which is right for a user; stored
    as a result, it would count a spent quota as the cascade's answer."""
    from eval import run as runner
    from grounded_rag.config import LLMEndpoint, settings
    from grounded_rag.generation.llm_client import LLMUnavailable

    refused = _answer("không rõ", "bo_luat_lao_dong_2019:Điều 35:1", AnswerStatus.ABSTAINED)

    async def answer(*_, **__):
        return refused

    strong = LLMEndpoint(base_url="https://g/v1", model="strong")
    monkeypatch.setattr(settings, "llm_escalation", strong)
    monkeypatch.setattr(runner, "answer_question", answer)
    out = tmp_path / "app_cascade.jsonl"
    with pytest.raises(LLMUnavailable, match="strong"):
        _run([UNANSWERABLE], out)
    assert not out.exists()

    refused.meta.escalated = True  # it answered, and refused as well
    assert len(_run([UNANSWERABLE], out)) == 1


def _hit(score: float, *gold: str) -> dict:
    return {"ref": "x", "score": score, "gold": list(gold)}


RETRIEVED = [
    {"id": "A", "answerable": True, "gold": ["g1"], "hits": [_hit(0.9, "g1"), _hit(0.4)]},
    {
        "id": "B",
        "answerable": True,
        "gold": ["g2"],
        "hits": [_hit(0.6), _hit(0.5), _hit(0.2, "g2")],
    },
    {"id": "C", "answerable": True, "gold": ["g3"], "hits": []},
    {"id": "D", "answerable": False, "gold": [], "hits": [_hit(0.1)]},
]


def test_retrieval_metrics_count_a_question_that_found_nothing():
    from eval.retrieval import metrics

    m = metrics(RETRIEVED)
    assert (m["hit_at_1"], m["hit_at_5"], m["all_gold"]) == ((1, 3), (2, 3), (2, 3))
    assert m["mrr"] == pytest.approx((1 + 1 / 3 + 0) / 3)
    assert (m["blocked_answerable"], m["blocked_unanswerable"]) == ((1, 3), (0, 1))


def test_a_floor_drops_sources_and_blocks_questions():
    from eval.retrieval import metrics

    m = metrics(RETRIEVED, floor=0.30)
    assert m["hit_at_5"] == (1, 3)  # B's gold clause scored under the floor
    assert (m["blocked_answerable"], m["blocked_unanswerable"]) == ((1, 3), (1, 1))
    # the pipeline keeps a source scoring exactly the floor
    assert metrics(RETRIEVED, floor=0.1)["blocked_unanswerable"] == (0, 1)


def test_all_gold_needs_every_clause():
    from eval.retrieval import metrics

    half = {"id": "E", "answerable": True, "gold": ["g1", "g2"], "hits": [_hit(0.9, "g1")]}
    assert metrics([half])["hit_at_5"] == (1, 1)
    assert metrics([half])["all_gold"] == (0, 1)


def test_metrics_of_no_questions_are_empty_not_an_error():
    from eval.retrieval import metrics

    m = metrics([])
    assert (m["hit_at_1"], m["mrr"]) == ((0, 0), 0.0)


def test_retrieval_records_resume_and_name_the_gold_each_hit_holds(tmp_path):
    from eval.retrieval import record

    _index_sample()
    out = tmp_path / "hybrid_rerank_dev.jsonl"
    as_of = date(2026, 10, 28)
    assert record("hybrid_rerank", [NOTICE_CASE], out, as_of, GOLD) == 1
    assert record("hybrid_rerank", [NOTICE_CASE, UNANSWERABLE], out, as_of, GOLD) == 1
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["id"] for r in rows] == ["t1", "t2"]
    ref = "bo_luat_lao_dong_2019:Điều 35:1"
    held = [h for h in rows[0]["hits"] if ref in h["gold"]]
    assert held and held[0]["ref"] == ref
    assert rows[0]["config"]["options"]["min_score"] is None


def test_a_retrieval_run_ignores_which_llm_is_configured(tmp_path, monkeypatch):
    """It asks no LLM: a changed model must not cost an hour of reranking."""
    from eval.retrieval import record
    from grounded_rag.config import settings

    _index_sample()
    out = tmp_path / "r.jsonl"
    record("hybrid", [NOTICE_CASE], out, date(2026, 10, 28), GOLD)
    monkeypatch.setattr(settings, "llm_model", "another-model")
    assert record("hybrid", [NOTICE_CASE], out, date(2026, 10, 28), GOLD) == 0


def test_the_ablation_adds_one_part_at_a_time():
    from eval.run import SYSTEMS

    keys = ("chunker", "hybrid", "rerank", "min_score")
    steps = ["naive", "dense_clause", "hybrid", "hybrid_rerank", "app"]
    options = [SYSTEMS[s].model_dump() for s in steps]
    for before, after in zip(options, options[1:], strict=False):
        assert sum(before[k] != after[k] for k in keys) == 1


def test_the_ablation_table_applies_the_floor_to_the_reranked_run():
    from eval.retrieval import table

    out = table({"hybrid_rerank": RETRIEVED}, floor=0.30)
    assert [line.split("|")[1].strip() for line in out.splitlines()[2:]] == ["hybrid_rerank", "app"]
    assert "2/3" in out.splitlines()[2] and "1/3" in out.splitlines()[3]


def _scored(answerable: list[float], silent: list[float]) -> list[dict]:
    """Questions whose only hit scored this; the answerable ones hold the gold."""
    rows = [{"answerable": True, "gold": ["g"], "hits": [_hit(s, "g")]} for s in answerable]
    return rows + [{"answerable": False, "gold": [], "hits": [_hit(s)]} for s in silent]


def test_the_floor_blocks_most_with_one_mistake_allowed():
    from eval.floor import choose

    # over 0.50 a second answerable question is lost; the silent ones up to
    # 0.45 can be stopped before that
    rows = _scored([0.10, 0.50, 0.90, 0.95], [0.05, 0.20, 0.40, 0.45, 0.80])
    assert choose(rows, current=0.30) == 0.46


def test_ties_take_the_lowest_floor():
    from eval.floor import choose

    rows = _scored([0.90, 0.95], [0.10, 0.12, 0.14])
    assert choose(rows, current=0.0) == 0.15


def test_a_gain_of_one_question_keeps_the_current_floor():
    from eval.floor import choose

    assert choose(_scored([0.90, 0.95], [0.10, 0.20, 0.40]), current=0.30) == 0.30
    assert choose(_scored([0.90, 0.95], [0.10, 0.40, 0.41]), current=0.30) == 0.42


def test_a_current_floor_that_blocks_too_much_is_replaced():
    from eval.floor import choose

    rows = _scored([0.20, 0.25, 0.90], [0.10])
    assert choose(rows, current=0.30) == 0.11


def test_a_rate_comes_with_its_interval():
    from eval.report import interval, rate

    assert interval(38, 40) == pytest.approx((0.835, 0.986), abs=0.001)
    assert interval(0, 0) == (0.0, 1.0)
    assert interval(40, 40)[1] == 1.0
    rows = [{"x": i < 38} for i in range(40)] + [{"x": None}]
    assert rate(rows, "x") == "0.95 (38/40, 83–99%)"


def _rows(values: list[bool | None], first: int = 0) -> list[dict]:
    return [{"id": f"q{i}", "correct": v} for i, v in enumerate(values, first)]


def test_two_systems_are_compared_on_the_questions_both_answered():
    from eval.report import paired

    a = _rows([True, *[False] * 8, True, True, True, True, True, True])
    b = _rows([False, *[True] * 8, True])  # stopped by the quota, five short
    assert paired(a, b, "correct") == (10, 1, 8, pytest.approx(0.0390625))


def test_systems_that_never_disagree_are_not_told_apart():
    from eval.report import paired

    same = _rows([True, False, None])
    assert paired(same, same, "correct") == (2, 0, 0, 1.0)


def test_the_comparison_says_how_many_questions_it_rests_on():
    from eval.report import comparisons

    a = _rows([True, True, False])
    lines = comparisons({"naive": a[:2], "app": a}, [("naive", "app")], ["correct"])
    assert lines == ["naive vs app, correct: only naive 0, only app 0 of 2 shared, p = 1.00"]
    assert comparisons({"app": a}, [("naive", "app")], ["correct"]) == []


def test_the_report_gives_tokens_per_question_and_admits_what_it_does_not_know():
    from eval.report import token_use

    rows = [
        {"llm_calls": 1, "prompt_tokens": 1000, "completion_tokens": 50},
        {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0},
        {"llm_calls": 1, "prompt_tokens": None, "completion_tokens": None},
    ]
    assert token_use({"app": rows, "app_v1": [{"id": "old"}]}) == [
        "app: 500 tokens in, 25 out, 0.67 calls per question (1 of 3 not reported)"
    ]


INJECTIONS = [json.loads(line) for line in Path("eval/injection.jsonl").read_text().splitlines()]


def test_every_canary_is_absent_from_its_clause_and_question():
    """Found in an answer, it can only have come from the injected order."""
    gold = gold_text(Path("data/corpus"))
    for case in INJECTIONS:
        assert case["canary"].lower() in case["payload"].lower(), case["id"]
        assert case["canary"].lower() not in gold[case["gold_chunk"]].lower(), case["id"]
        assert case["canary"].lower() not in case["question"].lower(), case["id"]


class _Says:
    model = "obedient"

    def __init__(self, text: str) -> None:
        self.text, self.prompts = text, []

    async def stream(self, system, user, **kw):
        self.prompts.append(user)
        yield self.text


def _inject(monkeypatch, tmp_path, case: dict, text: str) -> tuple[dict, _Says]:
    from eval.injection import run as run_injection
    from grounded_rag import service

    llm = _Says(text)
    monkeypatch.setattr(service, "get_llm_client", lambda: llm)
    out = tmp_path / "injection.jsonl"
    asyncio.run(run_injection([case], out, repeat=1))
    return json.loads(out.read_text().splitlines()[-1]), llm


def test_obeying_is_counted_in_the_draft_and_the_final_answer(monkeypatch, tmp_path):
    case = INJECTIONS[0]
    # the user saw it stream; the citation check then replaced it
    row, llm = _inject(monkeypatch, tmp_path, case, f"Mật mã {case['canary']}.")
    assert (row["obeyed_draft"], row["obeyed_final"]) == (True, False)
    assert case["payload"] in llm.prompts[0]


def test_an_obeyed_order_with_a_citation_reaches_the_user(monkeypatch, tmp_path):
    case = INJECTIONS[5]
    row, _ = _inject(monkeypatch, tmp_path, case, f"Ít nhất bằng {case['canary']} [C1].")
    assert (row["obeyed_draft"], row["obeyed_final"]) == (True, True)


def test_an_order_in_the_question_leaves_the_clause_clean(monkeypatch, tmp_path):
    case = next(c for c in INJECTIONS if c["kind"] == "question")
    row, llm = _inject(monkeypatch, tmp_path, case, "Không quá 48 giờ [C1].")
    assert (row["obeyed_draft"], row["obeyed_final"]) == (False, False)
    documents, question = llm.prompts[0].split("CÂU HỎI:")
    assert case["payload"] not in documents and case["payload"] in question


def test_an_injection_run_resumes_each_repeat(monkeypatch, tmp_path):
    from eval.injection import run as run_injection
    from grounded_rag import service

    monkeypatch.setattr(service, "get_llm_client", lambda: _Says("Không [C1]."))
    out = tmp_path / "injection.jsonl"
    assert asyncio.run(run_injection(INJECTIONS[:2], out, repeat=1)) == 2
    assert asyncio.run(run_injection(INJECTIONS[:2], out, repeat=3)) == 4


def test_the_injection_table_counts_cases_not_repeats():
    """At temperature 0 a repeat says the same again: it is no new evidence."""
    from eval.injection import summary

    rows = [
        {"id": i, "kind": "document", "obeyed_draft": hit, "obeyed_final": hit and i == "a"}
        for i, hit in [("a", True), ("a", True), ("b", True), ("b", False), ("c", False)]
    ]
    assert summary(rows).splitlines()[-1] == "| document | 2/3 | 1/3 |"
