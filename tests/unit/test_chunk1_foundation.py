"""
Chunk 1 Checkpoint — Foundation
Real test case: supplier portal brief flows through all foundation components.
"""
import json
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

SUPPLIER_BRIEF = (
    "We need a supplier portal for a mid-sized manufacturing company. "
    "Suppliers upload invoices, admins approve or reject with comments. "
    "Email notifications on status change. Around 500 suppliers."
)


# ── State schema tests ────────────────────────────────────────────────────────

def test_pipeline_state_creates_with_brief():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    assert state.project_id is not None
    assert len(state.project_id) == 36  # UUID
    assert state.pipeline_status == "running"
    assert state.completed_nodes == []
    assert state.client_brief == SUPPLIER_BRIEF


def test_pipeline_state_serializes_without_loss():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    json_str = state.model_dump_json()
    restored = PipelineState.model_validate_json(json_str)
    assert restored.client_brief == SUPPLIER_BRIEF
    assert restored.project_id == state.project_id
    assert restored.started_at == state.started_at


def test_pipeline_state_add_error():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    state = state.add_error("ba_machine", "NIM timeout")
    assert len(state.errors) == 1
    assert state.errors[0]["node"] == "ba_machine"


def test_pipeline_state_mark_complete():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    state = state.mark_complete("ba_machine")
    assert "ba_machine" in state.completed_nodes


# ── JSON extraction tests ─────────────────────────────────────────────────────

def test_json_extract_pure():
    from src.utils.json_extract import extract_json_from_text
    raw = '{"status": "ok", "count": 3}'
    result = extract_json_from_text(raw)
    assert json.loads(result)["status"] == "ok"


def test_json_extract_with_prose():
    from src.utils.json_extract import extract_json_from_text
    raw = 'Here is the result: {"verdict": "APPROVE", "score": 85} and done.'
    result = extract_json_from_text(raw)
    assert json.loads(result)["verdict"] == "APPROVE"


def test_json_extract_markdown_block():
    from src.utils.json_extract import extract_json_from_text
    raw = '```json\n{"status": "ok"}\n```'
    result = extract_json_from_text(raw)
    assert json.loads(result)["status"] == "ok"


def test_json_extract_no_json_raises():
    from src.utils.json_extract import extract_json_from_text
    with pytest.raises(ValueError):
        extract_json_from_text("No JSON here at all, just plain text.")


# ── Retry logic tests ─────────────────────────────────────────────────────────

def test_retry_succeeds_on_first_attempt():
    from src.utils.retry import with_exponential_backoff
    result = with_exponential_backoff(lambda: "success", max_retries=3)
    assert result == "success"


def test_retry_recovers_from_rate_limit():
    from src.utils.retry import with_exponential_backoff
    import time
    calls = []

    def flaky():
        calls.append(time.time())
        if len(calls) < 3:
            raise Exception("429 rate limit exceeded")
        return "recovered"

    result = with_exponential_backoff(flaky, max_retries=3, base_delay=0.05)
    assert result == "recovered"
    assert len(calls) == 3


def test_retry_raises_on_non_retryable():
    from src.utils.retry import with_exponential_backoff
    with pytest.raises(ValueError):
        with_exponential_backoff(
            lambda: (_ for _ in ()).throw(ValueError("bad input")),
            max_retries=3
        )


# ── Redis state store tests (using fakeredis — no live server needed) ─────────

@pytest.fixture
def fake_redis_store(monkeypatch):
    """Patch the Redis client with fakeredis for isolated testing."""
    import fakeredis
    import src.state.store as store_module
    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(store_module, "_redis_client", fake)
    return fake


def test_redis_save_and_load(fake_redis_store):
    """Save supplier portal state to Redis and retrieve it intact."""
    from src.state.schema import PipelineState
    from src.state.store import save_state, load_state, delete_state

    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    project_id = state.project_id

    save_state(project_id, state)
    loaded = load_state(project_id)

    assert loaded is not None
    assert loaded.client_brief == SUPPLIER_BRIEF
    assert loaded.project_id == project_id
    assert loaded.pipeline_status == "running"

    delete_state(project_id)
    assert load_state(project_id) is None


def test_redis_load_missing_returns_none(fake_redis_store):
    from src.state.store import load_state
    result = load_state("nonexistent-id-00000000-0000-0000")
    assert result is None


def test_redis_state_survives_partial_update(fake_redis_store):
    """State updated mid-pipeline persists correctly."""
    from src.state.schema import PipelineState
    from src.state.store import save_state, load_state

    state = PipelineState(client_brief=SUPPLIER_BRIEF)
    project_id = state.project_id

    # Simulate BA completing
    state = state.mark_complete("ba_machine")
    state = state.model_copy(update={"current_node": "pm_machine"})
    save_state(project_id, state)

    loaded = load_state(project_id)
    assert "ba_machine" in loaded.completed_nodes
    assert loaded.current_node == "pm_machine"


# ── NIM client config tests (no API call) ────────────────────────────────────

def test_nim_model_map_has_all_nodes():
    from src.config.models import NODE_MODEL_MAP
    required_nodes = [
        "ba_classifier", "ba_clarification", "ba_artifact", "ba_critic",
        "pm_agent", "pm_critic", "estimation", "code_backend", "code_frontend",
        "docs_agent",
    ]
    for node in required_nodes:
        assert node in NODE_MODEL_MAP, f"Missing model mapping for: {node}"


def test_nim_temperature_map_has_all_nodes():
    from src.config.models import NODE_TEMPERATURE_MAP
    for node, temp in NODE_TEMPERATURE_MAP.items():
        assert 0.0 <= temp <= 1.0, f"Invalid temperature {temp} for {node}"
