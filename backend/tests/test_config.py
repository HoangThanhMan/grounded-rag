from grounded_rag.config import RetrievalOptions, Settings


def test_the_app_retrieves_with_the_legal_defaults():
    opts = RetrievalOptions()
    assert opts == RetrievalOptions(
        chunker="structural",
        hybrid=True,
        rerank=True,
        top_k_dense=20,
        top_k_sparse=20,
        rerank_candidates=20,
        top_n=5,
        min_score=0.02,
    )


def test_generation_and_history_defaults():
    # the defaults themselves: conftest overrides several through the environment
    default = {name: f.default for name, f in Settings.model_fields.items()}
    assert (default["temperature"], default["max_tokens"], default["history_turns"]) == (
        0.0,
        512,
        3,
    )
    assert default["llm_base_url"] == "https://api.groq.com/openai/v1"
    assert default["database_url"] == "sqlite+aiosqlite:///./data/app.db"
    assert (default["max_upload_mb"], default["rate_limit_per_minute"]) == (10, 20)


def test_naive_retrieval_can_switch_the_floor_off():
    assert RetrievalOptions(min_score=None).min_score is None


def test_the_floor_is_set_from_the_environment(monkeypatch):
    from grounded_rag import config

    monkeypatch.setattr(config.settings, "retrieval_min_score", 0.12)
    assert RetrievalOptions().min_score == 0.12


def test_null_in_the_environment_turns_off_what_the_env_file_turns_on(tmp_path, monkeypatch):
    """An evaluation run unsets the cascade this way; ignored, it would measure
    the stronger model under the plain app's name."""
    env = tmp_path / ".env"
    env.write_text('LLM_ESCALATION={"base_url": "https://g/v1", "model": "strong"}\n')
    assert Settings(_env_file=env).llm_escalation.model == "strong"
    monkeypatch.setenv("LLM_ESCALATION", "null")
    assert Settings(_env_file=env).llm_escalation is None
