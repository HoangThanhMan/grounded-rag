"""End to end on the mock provider: no API key, no model weights."""

from datetime import date
from pathlib import Path

import pytest

from grounded_rag import service
from grounded_rag.config import RetrievalOptions
from grounded_rag.generation import prompts
from grounded_rag.generation.llm_client import LLMResponse, LLMUnavailable, Stream
from grounded_rag.generation.prompts import CONDENSE_SYSTEM_PROMPT
from grounded_rag.ingest.loaders import load_file
from grounded_rag.ingest.pipeline import ingest_file
from grounded_rag.service import DoneEvent, SourcesEvent, TokenEvent, answer_question, answer_stream
from grounded_rag.types import ABSTAIN_TEXT, AbstainReason, AnswerStatus, Turn, Usage

SAMPLE = Path("data/sample_corpus/bo_luat_lao_dong_2019.md")
NOTICE = "Người lao động nghỉ việc phải báo trước bao nhiêu ngày?"
HOURS = "Thời giờ làm việc bình thường tối đa trong một ngày là bao nhiêu giờ?"


@pytest.fixture(scope="module", autouse=True)
def indexed():
    ingest_file(SAMPLE, "bo_luat_lao_dong_2019", load_file(SAMPLE).meta)


class Scripted:
    """An LLM that says what the test tells it to, and remembers being asked."""

    def __init__(
        self,
        answer: str,
        condensed: str = "",
        model: str = "cheap",
        usage: Usage | None = None,
        condense_usage: Usage | None = None,
    ) -> None:
        self.answer, self.condensed, self.model = answer, condensed, model
        self.usage, self.condense_usage = usage, condense_usage
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system, user, **kw):
        self.calls.append((system, user))
        return LLMResponse(text=self.condensed, usage=self.condense_usage)

    def stream(self, system, user, **kw):
        self.calls.append((system, user))

        async def tokens(out):
            for word in self.answer.split(" "):
                yield word + " "
            out.usage = self.usage

        return Stream(tokens, model=self.model)


def _use(monkeypatch, llm, stronger=None) -> None:
    monkeypatch.setattr(service, "get_llm_client", lambda: llm)
    monkeypatch.setattr(service, "get_escalation_client", lambda: stronger)


@pytest.mark.asyncio
async def test_answers_with_a_valid_citation():
    answer = await answer_question(HOURS)
    assert answer.status is AnswerStatus.ANSWERED
    assert answer.citations == ["C1"]
    assert "[C1]" in answer.answer
    assert answer.sources[0].chunk.ref == "bo_luat_lao_dong_2019:Điều 105:1"
    assert [s.name for s in answer.meta.steps] == ["retrieve", "generate"]


@pytest.mark.asyncio
async def test_stream_emits_sources_then_tokens_then_done():
    kinds = [type(e) async for e in answer_stream(NOTICE)]
    assert kinds[0] is SourcesEvent
    assert kinds[-1] is DoneEvent
    assert set(kinds[1:-1]) == {TokenEvent}
    assert len(kinds) > 3


@pytest.mark.asyncio
async def test_bogus_citation_is_removed(monkeypatch):
    _use(monkeypatch, Scripted("Phải báo trước ít nhất 45 ngày [C1][C9]."))
    answer = await answer_question(NOTICE)
    assert "[C9]" not in answer.answer
    assert answer.citations == ["C1"]
    assert answer.status is AnswerStatus.ANSWERED


@pytest.mark.asyncio
async def test_answer_without_citation_is_refused(monkeypatch):
    _use(monkeypatch, Scripted("Phải báo trước ít nhất 45 ngày."))
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ABSTAINED
    assert answer.meta.abstain_reason is AbstainReason.NO_CITATION
    assert answer.answer == ABSTAIN_TEXT


@pytest.mark.asyncio
async def test_model_refusal_is_abstained(monkeypatch):
    _use(monkeypatch, Scripted(ABSTAIN_TEXT))
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ABSTAINED
    assert answer.meta.abstain_reason is AbstainReason.MODEL


@pytest.mark.asyncio
async def test_floor_stops_before_the_llm(monkeypatch):
    llm = Scripted("không được gọi [C1]")
    _use(monkeypatch, llm)
    answer = await answer_question(NOTICE, options=RetrievalOptions(min_score=2.0))
    assert answer.status is AnswerStatus.NO_CONTEXT
    assert answer.meta.abstain_reason is AbstainReason.RETRIEVAL_FLOOR
    assert llm.calls == []


@pytest.mark.asyncio
async def test_as_of_before_any_law_is_no_context():
    answer = await answer_question(NOTICE, as_of=date(2010, 1, 1))
    assert answer.status is AnswerStatus.NO_CONTEXT
    assert answer.sources == []


@pytest.mark.asyncio
async def test_follow_up_is_condensed(monkeypatch):
    llm = Scripted("Ít nhất 45 ngày [C1].", condensed="Thời hạn báo trước khi nghỉ việc")
    _use(monkeypatch, llm)
    history = [Turn(role="user", content=NOTICE), Turn(role="assistant", content="45 ngày [C1].")]
    answer = await answer_question("Còn hợp đồng có thời hạn thì sao?", history=history)
    assert answer.standalone_question == "Thời hạn báo trước khi nghỉ việc"
    assert llm.calls[0][0] == CONDENSE_SYSTEM_PROMPT
    assert NOTICE in llm.calls[0][1]


@pytest.mark.asyncio
async def test_first_question_is_not_condensed(monkeypatch):
    llm = Scripted("Ít nhất 45 ngày [C1].")
    _use(monkeypatch, llm)
    answer = await answer_question(NOTICE)
    assert answer.standalone_question == NOTICE
    assert len(llm.calls) == 1


def test_today_is_the_day_in_vietnam():
    from datetime import UTC, datetime

    from grounded_rag.service import law_today

    # 23:30 UTC on the 27th is 06:30 on the 28th in Hà Nội
    assert law_today(datetime(2026, 10, 27, 23, 30, tzinfo=UTC)) == date(2026, 10, 28)


@pytest.mark.asyncio
async def test_an_answer_cut_off_at_max_tokens_is_refused(monkeypatch):
    """A legal answer cut mid-sentence can drop the condition that matters."""

    class CutOff:
        finish_reason = "length"

        def __init__(self):
            self._words = iter(["Phải ", "báo ", "trước [C1] ", "trừ khi"])

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._words)
            except StopIteration:
                raise StopAsyncIteration from None

    class Llm:
        async def complete(self, *a, **kw):
            return LLMResponse(text="")

        def stream(self, *a, **kw):
            return CutOff()

    _use(monkeypatch, Llm())
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ABSTAINED
    assert answer.meta.abstain_reason == "truncated"


@pytest.mark.asyncio
async def test_an_uncited_answer_is_asked_again_of_the_stronger_model(monkeypatch):
    stronger = Scripted("Phải báo trước ít nhất 45 ngày [C1].", model="strong")
    _use(monkeypatch, Scripted("Phải báo trước ít nhất 45 ngày."), stronger)
    events = [e async for e in answer_stream(NOTICE)]
    kinds = [type(e).__name__ for e in events]
    retry = kinds.index("RetryEvent")
    assert "TokenEvent" in kinds[:retry] and "TokenEvent" in kinds[retry:]
    assert events[retry].reason is AbstainReason.NO_CITATION
    answer = events[-1].answer
    assert answer.status is AnswerStatus.ANSWERED and answer.citations == ["C1"]
    assert (answer.meta.model, answer.meta.escalated) == ("strong", True)
    # the same prompt, sources included: only the model changes
    assert stronger.calls[0][1].startswith("TÀI LIỆU:\n[C1]")


@pytest.mark.asyncio
async def test_a_refusal_despite_good_sources_is_asked_again(monkeypatch):
    stronger = Scripted("Phải báo trước ít nhất 45 ngày [C1].", model="strong")
    _use(monkeypatch, Scripted(ABSTAIN_TEXT), stronger)
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ANSWERED
    assert answer.meta.escalated


@pytest.mark.asyncio
async def test_a_good_answer_never_reaches_the_stronger_model(monkeypatch):
    stronger = Scripted("không được gọi [C1]", model="strong")
    _use(monkeypatch, Scripted("Phải báo trước ít nhất 45 ngày [C1]."), stronger)
    answer = await answer_question(NOTICE)
    assert stronger.calls == []
    assert (answer.meta.model, answer.meta.escalated) == ("cheap", False)


@pytest.mark.asyncio
async def test_a_question_below_the_floor_is_not_escalated(monkeypatch):
    """Nothing relevant was found: a stronger model has nothing more to read."""
    stronger = Scripted("không được gọi [C1]", model="strong")
    _use(monkeypatch, Scripted("không được gọi [C1]"), stronger)
    answer = await answer_question(NOTICE, options=RetrievalOptions(min_score=2.0))
    assert answer.status is AnswerStatus.NO_CONTEXT
    assert stronger.calls == []


@pytest.mark.asyncio
async def test_the_stronger_models_answer_is_checked_too(monkeypatch):
    _use(monkeypatch, Scripted("45 ngày."), Scripted("Vẫn 45 ngày.", model="strong"))
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ABSTAINED
    assert answer.meta.abstain_reason is AbstainReason.NO_CITATION
    assert answer.meta.escalated


@pytest.mark.asyncio
async def test_a_stronger_model_that_is_down_leaves_the_first_refusal(monkeypatch):
    """A second opinion that fails is no reason to fail the question."""

    class Down(Scripted):
        async def stream(self, system, user, **kw):
            raise LLMUnavailable("busy")
            yield  # an async generator, like the real stream

    _use(monkeypatch, Scripted("45 ngày."), Down("", model="strong"))
    answer = await answer_question(NOTICE)
    assert answer.status is AnswerStatus.ABSTAINED
    assert answer.meta.abstain_reason is AbstainReason.NO_CITATION
    assert answer.meta.model == "cheap"


class FellBack(Scripted):
    """A failover chain whose first model was down: the stream says who answered."""

    def stream(self, system, user, **kw):
        tokens = super().stream(system, user, **kw)

        class Answered:
            model, finish_reason = "spare", None

            def __aiter__(self):
                return aiter(tokens)

        return Answered()


@pytest.mark.asyncio
async def test_an_answer_from_a_fallback_model_says_so(monkeypatch):
    _use(monkeypatch, FellBack("Phải báo trước ít nhất 45 ngày [C1]."))
    answer = await answer_question(NOTICE)
    assert (answer.meta.model, answer.meta.fallback) == ("spare", True)


@pytest.mark.asyncio
async def test_the_first_model_answering_is_no_fallback(monkeypatch):
    _use(monkeypatch, Scripted("Phải báo trước ít nhất 45 ngày [C1]."))
    answer = await answer_question(NOTICE)
    assert (answer.meta.model, answer.meta.fallback) == ("cheap", False)


HISTORY = [
    Turn(role="user", content=HOURS),
    Turn(role="assistant", content="Không quá 08 giờ [C1]."),
]


@pytest.mark.asyncio
async def test_usage_adds_up_every_call(monkeypatch):
    """The rewrite, the draft that failed and the second try are all paid for."""
    first = Scripted(
        "45 ngày.",
        condensed=NOTICE,
        usage=Usage(prompt_tokens=900, completion_tokens=40),
        condense_usage=Usage(prompt_tokens=100, completion_tokens=10),
    )
    stronger = Scripted(
        "Ít nhất 45 ngày [C1].",
        model="strong",
        usage=Usage(prompt_tokens=900, completion_tokens=50),
    )
    _use(monkeypatch, first, stronger)
    answer = await answer_question("Còn nghỉ việc?", history=HISTORY)
    assert answer.meta.escalated
    assert answer.meta.llm_calls == 3
    assert answer.meta.usage == Usage(prompt_tokens=1900, completion_tokens=100)


@pytest.mark.asyncio
async def test_one_unreported_call_makes_the_total_unknown(monkeypatch):
    llm = Scripted(
        "Ít nhất 45 ngày [C1].",
        condensed=NOTICE,
        usage=Usage(prompt_tokens=900, completion_tokens=40),
    )
    _use(monkeypatch, llm)
    answer = await answer_question("Còn nghỉ việc?", history=HISTORY)
    assert answer.meta.llm_calls == 2
    assert answer.meta.usage is None


@pytest.mark.asyncio
async def test_a_refusal_below_the_floor_costs_nothing():
    answer = await answer_question(NOTICE, options=RetrievalOptions(min_score=2.0))
    assert answer.meta.llm_calls == 0
    assert answer.meta.usage == Usage()


@pytest.mark.asyncio
async def test_a_stronger_model_that_is_down_makes_the_cost_unknown(monkeypatch):
    """It was asked, and what it used before failing was never reported."""

    class Down(Scripted):
        async def stream(self, system, user, **kw):
            raise LLMUnavailable("busy")
            yield

    first = Scripted("45 ngày.", usage=Usage(prompt_tokens=900, completion_tokens=40))
    _use(monkeypatch, first, Down("", model="strong"))
    answer = await answer_question(NOTICE)
    assert answer.meta.llm_calls == 2
    assert answer.meta.usage is None


@pytest.mark.asyncio
async def test_an_answer_names_the_prompt_it_was_made_with():
    answer = await answer_question(HOURS)
    assert answer.meta.prompt_version == prompts.PROMPT_VERSION
    assert len(prompts.PROMPT_VERSION) == 12


@pytest.mark.parametrize("part", ["SYSTEM_PROMPT", "CONDENSE_SYSTEM_PROMPT", "ANSWER_REMINDER"])
def test_the_prompt_version_changes_with_any_part_of_the_prompt(monkeypatch, part):
    assert prompts.prompt_version() == prompts.PROMPT_VERSION
    monkeypatch.setattr(prompts, part, "khác")
    assert prompts.prompt_version() != prompts.PROMPT_VERSION


@pytest.mark.asyncio
async def test_tokens_are_counted_per_model(monkeypatch):
    from prometheus_client import REGISTRY

    def count(model, kind):
        labels = {"model": model, "kind": kind}
        return REGISTRY.get_sample_value("grounded_rag_llm_tokens_total", labels) or 0

    first = Scripted(
        "45 ngày.", model="count-a", usage=Usage(prompt_tokens=900, completion_tokens=40)
    )
    second = Scripted(
        "45 ngày [C1].", model="count-b", usage=Usage(prompt_tokens=900, completion_tokens=50)
    )
    _use(monkeypatch, first, second)
    await answer_question(NOTICE)
    assert (count("count-a", "prompt"), count("count-a", "completion")) == (900, 40)
    assert (count("count-b", "prompt"), count("count-b", "completion")) == (900, 50)
