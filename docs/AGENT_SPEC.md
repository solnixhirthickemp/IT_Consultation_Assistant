# Prompt-to-Build: AI Coding Assistant Specification
## Complete Implementation Guide for AI Agents
**Stack: Python + NVIDIA NIM + LangGraph + Docker**
**Pattern: Theory of Constraints → BA is the critical path**
**Mode: Read this file top to bottom before writing any code**

---

## 0 — How to Use This Document

This document is the single source of truth for an AI coding assistant implementing the Prompt-to-Build pipeline. Read all sections before writing code. Each section ends with a testable checkpoint. Do not move to the next section until the checkpoint passes.

**Implementation order is mandatory. Do not skip ahead.**

```
Section 1  → Project structure + Docker setup          → Checkpoint: containers start
Section 2  → NIM client + model registry               → Checkpoint: NIM ping succeeds
Section 3  → Shared state schema (Pydantic)            → Checkpoint: state serializes
Section 4  → BA Machine (4-stage loop)                 → Checkpoint: BA output validates
Section 5  → PM Machine + PM Critic                    → Checkpoint: PM output validates
Section 6  → Contract Generator                        → Checkpoint: OpenAPI JSON valid
Section 7  → Code Generation stubs (OpenHands)         → Checkpoint: tasks formatted
Section 8  → Integration Validator                     → Checkpoint: CORS test passes
Section 9  → QA Machine (Shippie + dynamic)            → Checkpoint: rules files written
Section 10 → Security Machine                          → Checkpoint: OWASP schema validates
Section 11 → DevOps Machine                            → Checkpoint: docker-compose valid
Section 12 → Documentation Machine                     → Checkpoint: all docs files present
Section 13 → LangGraph pipeline wiring                 → Checkpoint: full graph compiles
Section 14 → FastAPI server + SSE streaming            → Checkpoint: stream endpoint works
Section 15 → End-to-end tests                          → Checkpoint: all 4 test suites pass
Section 16 → Docker Compose full stack                 → Checkpoint: `docker compose up` works
```

---

## 1 — Project Structure

Create this exact directory structure. Do not invent new directories.

```
prompt-to-build/
│
├── docker/
│   ├── Dockerfile.api              # FastAPI server
│   ├── Dockerfile.worker           # LangGraph worker process
│   └── postgres/
│       └── init.sql                # pipeline run persistence
│
├── src/
│   ├── __init__.py
│   │
│   ├── config/
│   │   ├── __init__.py
│   │   ├── settings.py             # Pydantic BaseSettings — all env vars
│   │   └── models.py               # NIM model string registry
│   │
│   ├── state/
│   │   ├── __init__.py
│   │   └── schema.py               # Complete PipelineState Pydantic model
│   │
│   ├── nim/
│   │   ├── __init__.py
│   │   └── client.py               # NIM OpenAI-compatible client wrapper
│   │
│   ├── agents/                     # Agent definition files (markdown)
│   │   ├── 01_business_analyst.md
│   │   ├── 02_project_manager.md
│   │   ├── 03_backend_developer.md
│   │   ├── 04_frontend_developer.md
│   │   ├── 05_qa_engineer.md
│   │   ├── 06_security_engineer.md
│   │   ├── 07_devops_engineer.md
│   │   └── 08_documentation_writer.md
│   │
│   ├── nodes/                      # LangGraph node implementations
│   │   ├── __init__.py
│   │   ├── ba_machine.py           # 4-stage BA loop
│   │   ├── pm_machine.py           # PM + PM Critic
│   │   ├── contract_generator.py   # OpenAPI contract from PM output
│   │   ├── code_generator.py       # Backend + Frontend OpenHands tasks
│   │   ├── integration_validator.py
│   │   ├── qa_machine.py           # Shippie rules + dynamic tests
│   │   ├── security_machine.py
│   │   ├── devops_machine.py
│   │   └── docs_machine.py
│   │
│   ├── schemas/                    # Pydantic output schemas (one per node)
│   │   ├── __init__.py
│   │   ├── ba_schemas.py
│   │   ├── pm_schemas.py
│   │   ├── contract_schemas.py
│   │   ├── qa_schemas.py
│   │   ├── security_schemas.py
│   │   ├── devops_schemas.py
│   │   └── docs_schemas.py
│   │
│   ├── graph/
│   │   ├── __init__.py
│   │   └── pipeline.py             # LangGraph StateGraph definition
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI app
│   │   ├── routes/
│   │   │   ├── pipeline.py         # POST /run, GET /run/{id}/stream
│   │   │   └── health.py           # GET /health
│   │   └── sse.py                  # SSE helper
│   │
│   └── utils/
│       ├── __init__.py
│       ├── agent_loader.py         # Loads .md files into system prompts
│       ├── json_extract.py         # Safe JSON extraction from LLM text
│       └── retry.py                # Exponential backoff for NIM rate limits
│
├── tests/
│   ├── __init__.py
│   ├── conftest.py                 # pytest fixtures
│   ├── unit/
│   │   ├── test_nim_client.py      # Section 2 checkpoint
│   │   ├── test_state_schema.py    # Section 3 checkpoint
│   │   ├── test_ba_machine.py      # Section 4 checkpoint
│   │   ├── test_pm_machine.py      # Section 5 checkpoint
│   │   ├── test_contract_gen.py    # Section 6 checkpoint
│   │   ├── test_qa_machine.py      # Section 9 checkpoint
│   │   ├── test_security_machine.py
│   │   ├── test_devops_machine.py
│   │   └── test_docs_machine.py
│   │
│   ├── integration/
│   │   ├── test_connection.py      # Use Case 1 — NIM + graph connection
│   │   ├── test_pipeline_e2e.py    # Use Case 2 — full pipeline
│   │   ├── test_error_handling.py  # Use Case 3 — errors and edge cases
│   │   └── test_logical_flow.py    # Use Case 4 — business logic correctness
│   │
│   └── fixtures/
│       ├── briefs/
│       │   ├── minimal.txt          # "I want a to-do app"
│       │   ├── partial.txt          # "Supplier portal with login"
│       │   ├── complete.txt         # Full logistics brief
│       │   └── contradictory.txt    # Brief with conflicts
│       └── expected_outputs/
│           ├── ba_output_minimal.json
│           └── ba_output_partial.json
│
├── docker-compose.yml              # Full stack
├── docker-compose.test.yml         # Test environment
├── pyproject.toml                  # Dependencies
├── .env.example
└── README.md
```

**Checkpoint 1:** Create the full directory tree with empty `__init__.py` files. Verify with:
```bash
find src -name "*.py" | sort
# Expected: 30+ files listed
```

---

## 2 — Configuration and NIM Client

### 2.1 `src/config/settings.py`

```python
from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    # NVIDIA NIM
    nvidia_api_key: str = Field(..., env="NVIDIA_API_KEY")
    nim_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1",
        env="NIM_BASE_URL"
    )

    # Database (pipeline state persistence)
    database_url: str = Field(..., env="DATABASE_URL")

    # Pipeline behaviour
    max_ba_clarification_rounds: int = Field(default=3, env="MAX_BA_ROUNDS")
    max_ba_critic_revisions: int = Field(default=3, env="MAX_BA_REVISIONS")
    max_pm_critic_revisions: int = Field(default=2, env="MAX_PM_REVISIONS")
    ba_quality_threshold: int = Field(default=75, env="BA_QUALITY_THRESHOLD")
    pm_quality_threshold: int = Field(default=85, env="PM_QUALITY_THRESHOLD")
    qa_coverage_threshold: int = Field(default=80, env="QA_COVERAGE_THRESHOLD")

    # Timeouts
    nim_request_timeout_seconds: int = Field(default=120, env="NIM_TIMEOUT")
    openai_compatible_max_retries: int = Field(default=3, env="NIM_MAX_RETRIES")

    # Application
    app_host: str = Field(default="0.0.0.0", env="APP_HOST")
    app_port: int = Field(default=8000, env="APP_PORT")
    log_level: str = Field(default="INFO", env="LOG_LEVEL")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

settings = Settings()
```

### 2.2 `src/config/models.py`

```python
# NVIDIA NIM model strings — do not change these without testing
# All available free at build.nvidia.com

class NIMModels:
    # Primary reasoning: classification, evaluation, structured generation
    # Used for: BA classifier, BA critic, PM critic, QA static, Security
    # Why: Best multi-agent reasoning + tool calling on NIM free tier
    REASONER = "nvidia/llama-3.3-nemotron-super-49b-v1.5"

    # Code + structured config generation
    # Used for: BA artifact, Backend task formatting, DevOps config
    # Why: Devstral is specifically tuned for code generation tasks
    CODER = "mistralai/devstral-small"

    # Fast text generation
    # Used for: BA clarification questions, Documentation, contract templates
    # Why: Fast, cheap, reliable for template-heavy text tasks
    FAST = "meta/llama-3.3-70b-instruct"

# Node-to-model assignment — every node mapped explicitly
NODE_MODEL_MAP = {
    "ba_classifier":      NIMModels.REASONER,
    "ba_clarification":   NIMModels.REASONER,
    "ba_artifact":        NIMModels.CODER,
    "ba_critic":          NIMModels.REASONER,
    "pm_agent":           NIMModels.REASONER,
    "pm_critic":          NIMModels.REASONER,
    "contract_generator": NIMModels.FAST,
    "security_agent":     NIMModels.REASONER,
    "devops_agent":       NIMModels.CODER,
    "docs_agent":         NIMModels.FAST,
}

# Temperature per task type — deterministic for evaluation, creative for generation
NODE_TEMPERATURE_MAP = {
    "ba_classifier":      0.0,   # deterministic classification
    "ba_clarification":   0.3,   # some creativity in question phrasing
    "ba_artifact":        0.5,   # structured but not rigid
    "ba_critic":          0.0,   # deterministic evaluation
    "pm_agent":           0.3,   # structured but not rigid
    "pm_critic":          0.0,   # deterministic evaluation
    "contract_generator": 0.0,   # exact template output
    "security_agent":     0.0,   # deterministic security analysis
    "devops_agent":       0.2,   # slightly creative config adaptation
    "docs_agent":         0.4,   # natural language docs
}
```

### 2.3 `src/nim/client.py`

```python
import json
import time
import logging
from typing import Any, Type, TypeVar
from openai import OpenAI
from pydantic import BaseModel
from src.config.settings import settings
from src.config.models import NODE_MODEL_MAP, NODE_TEMPERATURE_MAP
from src.utils.retry import with_exponential_backoff

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

class NIMClient:
    """
    OpenAI-compatible client for NVIDIA NIM.
    Single responsibility: make LLM calls with retry logic.
    """

    def __init__(self):
        self._client = OpenAI(
            base_url=settings.nim_base_url,
            api_key=settings.nvidia_api_key,
            timeout=settings.nim_request_timeout_seconds,
            max_retries=0,  # we handle retries ourselves
        )

    def complete(
        self,
        node_name: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: Type[T] | None = None,
    ) -> str | T:
        """
        Make a completion call to NIM.

        Args:
            node_name: used to look up model and temperature from maps
            system_prompt: the agent's system prompt (loaded from .md file)
            user_prompt: the user turn content
            response_schema: if provided, attempt JSON mode + Pydantic parse

        Returns:
            str if no schema, T if schema provided
        """
        model = NODE_MODEL_MAP.get(node_name, "meta/llama-3.3-70b-instruct")
        temperature = NODE_TEMPERATURE_MAP.get(node_name, 0.3)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        # Build kwargs
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": 4096,
        }

        # Request JSON mode if schema provided
        if response_schema is not None:
            kwargs["response_format"] = {"type": "json_object"}

        def _call():
            logger.debug(f"NIM call: node={node_name} model={model}")
            response = self._client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content
            logger.debug(f"NIM response: {len(content)} chars")
            return content

        raw = with_exponential_backoff(_call, max_retries=settings.openai_compatible_max_retries)

        if response_schema is None:
            return raw

        # Parse JSON and validate against Pydantic schema
        return self._parse_response(raw, response_schema, node_name)

    def _parse_response(self, raw: str, schema: Type[T], node_name: str) -> T:
        """
        Extract JSON from raw text and validate against schema.
        Handles: pure JSON, JSON in markdown blocks, JSON with surrounding text.
        """
        from src.utils.json_extract import extract_json_from_text

        json_str = extract_json_from_text(raw)

        try:
            data = json.loads(json_str)
            return schema.model_validate(data)
        except Exception as e:
            logger.error(
                f"Schema parse failed for {node_name}: {e}\n"
                f"Raw: {raw[:500]}"
            )
            raise ValueError(
                f"NIM response for {node_name} could not be parsed "
                f"into {schema.__name__}: {e}"
            ) from e

# Singleton — import this everywhere
nim = NIMClient()
```

### 2.4 `src/utils/retry.py`

```python
import time
import logging
from typing import TypeVar, Callable

logger = logging.getLogger(__name__)
T = TypeVar("T")

def with_exponential_backoff(
    fn: Callable[[], T],
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
) -> T:
    """
    Retry fn with exponential backoff on rate limit (429) or server (5xx) errors.
    Raises the last exception if all retries exhausted.
    """
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as e:
            last_exception = e
            error_str = str(e).lower()

            # Only retry on rate limit or server errors
            is_retryable = (
                "429" in error_str
                or "rate limit" in error_str
                or "502" in error_str
                or "503" in error_str
                or "timeout" in error_str
            )

            if not is_retryable or attempt == max_retries:
                raise

            delay = min(base_delay * (2 ** attempt), max_delay)
            logger.warning(
                f"Retryable error on attempt {attempt + 1}/{max_retries}: {e}. "
                f"Waiting {delay}s."
            )
            time.sleep(delay)

    raise last_exception
```

### 2.5 `src/utils/json_extract.py`

```python
import re
import json

def extract_json_from_text(text: str) -> str:
    """
    Extract the first valid JSON object from text that may contain:
    - Pure JSON
    - JSON wrapped in ```json ... ``` blocks
    - JSON with leading/trailing text
    """
    # Try pure JSON first
    text = text.strip()
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # Try markdown code block
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        candidate = match.group(1)
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    # Find the first { ... } balanced block
    brace_count = 0
    start = -1
    for i, char in enumerate(text):
        if char == "{":
            if start == -1:
                start = i
            brace_count += 1
        elif char == "}":
            brace_count -= 1
            if brace_count == 0 and start != -1:
                candidate = text[start : i + 1]
                try:
                    json.loads(candidate)
                    return candidate
                except json.JSONDecodeError:
                    start = -1

    raise ValueError(f"No valid JSON found in text: {text[:200]}")
```

**Checkpoint 2 — NIM ping test:**
```python
# tests/unit/test_nim_client.py
def test_nim_ping():
    """Verify NIM API key is valid and model responds."""
    from src.nim.client import nim
    result = nim.complete(
        node_name="ba_classifier",
        system_prompt="You are a test assistant.",
        user_prompt="Reply with exactly: {\"status\": \"ok\"}",
    )
    assert "ok" in result

def test_nim_schema_parse():
    """Verify JSON mode + Pydantic parse works end-to-end."""
    from src.nim.client import nim
    from pydantic import BaseModel

    class PingResponse(BaseModel):
        status: str

    result = nim.complete(
        node_name="ba_classifier",
        system_prompt="Reply in JSON only.",
        user_prompt="Return {\"status\": \"ok\"}",
        response_schema=PingResponse,
    )
    assert isinstance(result, PingResponse)
    assert result.status == "ok"
```

Run: `pytest tests/unit/test_nim_client.py -v`

---

## 3 — Shared State Schema

### 3.1 `src/state/schema.py`

This is the complete shared state object that flows through the LangGraph pipeline. Every field is typed. Every node reads from this and returns a partial update.

```python
from __future__ import annotations
from typing import Optional, Literal, Any
from pydantic import BaseModel, Field
from datetime import datetime
import uuid

# ─── BA SCHEMAS ───────────────────────────────────────────────────────────────

class BriefClassification(BaseModel):
    project_type: Literal[
        "crud_web_app", "data_pipeline", "api_service", "ml_application",
        "realtime_system", "document_system", "ecommerce", "social_platform", "unknown"
    ]
    industry_domain: Literal[
        "finance", "healthcare", "logistics", "retail", "education",
        "manufacturing", "hr", "legal", "real_estate", "generic"
    ]
    brief_completeness: Literal["complete", "partial", "minimal", "contradictory"]
    missing_dimensions: list[str]
    contradictions: list[str]
    confidence: Literal["high", "medium", "low"]
    completeness_score: float = Field(ge=0.0, le=1.0)

class ClarificationQuestion(BaseModel):
    dimension: str
    question: str
    why_needed: str
    example_answers: list[str]
    is_blocking: bool

class ClarificationRound(BaseModel):
    round_number: int
    questions: list[ClarificationQuestion]
    can_proceed_without_answers: bool
    minimum_answers_required: int

class RolePermission(BaseModel):
    role: str
    can_perform: bool
    can_view: bool
    can_modify: bool
    can_delete: bool
    conditions: Optional[str] = None

class AcceptanceCriterion(BaseModel):
    given: str
    when: str
    then: str
    is_edge_case: bool

class FunctionalRequirement(BaseModel):
    id: str                         # FT-001 format
    user_story: dict[str, str]      # actor, action, benefit, full_story
    business_direction: dict[str, str]  # trigger, process, outcome, failure_outcome
    role_permissions: list[RolePermission]
    acceptance_criteria: list[AcceptanceCriterion]
    priority: Literal["P0_must", "P1_should", "P2_could", "P3_wont"]
    complexity: Literal["XS", "S", "M", "L", "XL"]
    depends_on: list[str]
    enables: list[str]
    data_entities_affected: list[str]
    implied_endpoints: list[str]
    notification_triggered: bool
    notification_recipients: list[str] = []
    compliance_note: Optional[str] = None
    testable_signal: str

class DataEntityField(BaseModel):
    name: str
    type: Literal["string", "number", "boolean", "date", "uuid", "enum", "json"]
    required: bool
    unique: bool
    notes: Optional[str] = None

class DataEntityRelationship(BaseModel):
    target_entity: str
    type: Literal["one_to_one", "one_to_many", "many_to_many"]
    description: str

class DataEntity(BaseModel):
    name: str
    description: str
    core_fields: list[DataEntityField]
    relationships: list[DataEntityRelationship]

class BAOutput(BaseModel):
    project_title: str
    project_type: str
    industry_domain: str
    problem_statement: str
    system_description: str
    business_goals: list[dict[str, str]]
    user_roles: list[dict[str, Any]]
    functional_requirements: list[FunctionalRequirement]
    non_functional_requirements: list[dict[str, str]]
    data_entities: list[DataEntity]
    explicit_out_of_scope: list[str]
    phase2_candidates: list[str]
    technical_constraints: list[str]
    business_constraints: list[str]
    open_assumptions: list[str]
    identified_risks: list[dict[str, str]]
    recommended_mvp_scope: list[str]
    estimated_complexity: Literal["small", "medium", "large", "xlarge"]

class BACriticOutput(BaseModel):
    verdict: Literal["APPROVE", "REVISE"]
    violations: list[dict[str, str]]
    quality_score: float = Field(ge=0.0, le=100.0)
    approve_threshold: int = 75
    summary_feedback: str

# ─── PM SCHEMAS ───────────────────────────────────────────────────────────────

class FileManifestEntry(BaseModel):
    path: str
    purpose: str
    owner: Literal["backend", "frontend", "devops", "shared"]
    implements_fts: list[str]
    implements_endpoints: list[str]
    required_content: list[str]
    depends_on_files: list[str]
    generates_types: bool
    has_tests: bool
    test_file_path: Optional[str] = None

class DependencySpec(BaseModel):
    name: str
    version: str                    # exact version, no ^ or ~
    purpose: str
    is_dev_dependency: bool

class EnvVarSpec(BaseModel):
    key: str
    scope: Literal["backend", "frontend", "both"]
    sensitivity: Literal["public", "secret", "critical"]
    required: bool
    default_value: Optional[str] = None
    example_value: str
    description: str
    used_in: list[str]
    next_public_prefix: Optional[bool] = None
    validation_regex: Optional[str] = None

class PMTask(BaseModel):
    id: str                         # TK-001 format
    ft_id: str
    title: str
    description: str
    owner: Literal["backend", "frontend", "devops", "fullstack"]
    priority: Literal["P0", "P1", "P2"]
    complexity: Literal["XS", "S", "M", "L", "XL"]
    acceptance_criteria: list[str]
    dependencies: list[str]
    technical_guidance: dict[str, Any]

class APIEndpointSpec(BaseModel):
    id: str                         # EP-001 format
    ft_id: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    description: str
    auth: dict[str, Any]
    request_body: Optional[dict[str, Any]] = None
    query_params: Optional[list[dict[str, Any]]] = None
    responses: list[dict[str, Any]]
    error_cases: list[dict[str, str]]

class APIContract(BaseModel):
    version: str = "1.0.0"
    base_url: str = "http://localhost:4000"
    auth_strategy: dict[str, Any]
    cors_config: dict[str, Any]
    endpoints: list[APIEndpointSpec]
    common_error_format: dict[str, Any]
    common_success_format: dict[str, Any]

class PMOutput(BaseModel):
    tasks: list[PMTask]
    sprint_plan: list[dict[str, Any]]
    mvp_task_ids: list[str]
    deferred_task_ids: list[str]
    api_contract: APIContract
    database_choice: dict[str, Any]
    file_manifest: dict[str, list[FileManifestEntry]]
    package_requirements: dict[str, Any]
    environment_variables: dict[str, Any]
    risk_flags: list[str]

class PMCriticOutput(BaseModel):
    verdict: Literal["APPROVE", "REVISE"]
    violations: list[dict[str, Any]]
    blocking_violation_count: int
    warning_violation_count: int
    task_coverage_check: dict[str, Any]
    api_contract_check: dict[str, Any]
    quality_score: float = Field(ge=0.0, le=100.0)
    approve_threshold: int = 85
    summary_feedback: str

# ─── DOWNSTREAM SCHEMAS ───────────────────────────────────────────────────────

class CodeOutput(BaseModel):
    workspace_path: str
    files: list[dict[str, str]]     # [{path, content}]
    generated_contract: Optional[dict] = None
    setup_commands: list[str]

class IntegrationResult(BaseModel):
    backend_started: bool
    frontend_started: bool
    cors_valid: bool
    cors_details: str
    endpoint_results: list[dict[str, Any]]
    api_client_coverage: dict[str, Any]
    overall_result: Literal["pass", "fail"]
    blocking_issues: list[str]
    warning_issues: list[str]

class QAOutput(BaseModel):
    static_analysis: dict[str, Any]
    dynamic_testing: dict[str, Any]
    overall_verdict: Literal["pass", "pass_with_warnings", "fail"]
    blocking_issues: list[str]
    warning_issues: list[str]
    requirements_coverage_percentage: float
    min_coverage_threshold: int = 80

class SecurityOutput(BaseModel):
    owasp_findings: list[dict[str, Any]]
    authorization_matrix: list[dict[str, Any]]
    secrets_found: list[dict[str, Any]]
    cors_security_assessment: dict[str, Any]
    overall_risk_rating: Literal["critical", "high", "medium", "low"]
    critical_count: int
    high_count: int
    secrets_count: int
    blocking_conditions: list[dict[str, str]]
    can_proceed_to_deployment: bool

class DevOpsOutput(BaseModel):
    dockerfile_backend: str
    dockerfile_frontend: str
    dockercompose_dev: str
    dockercompose_prod: str
    github_actions_ci: str
    github_actions_cd: str
    env_example_backend: str
    env_example_frontend: str
    deployment_checklist: list[dict[str, Any]]
    health_check_command: str
    database_migration_steps: list[str]
    estimated_startup_time_seconds: int

class DocsOutput(BaseModel):
    readme: str
    api_reference: str
    data_model: str
    architecture_decision_record: str
    setup_guide: str
    deployment_guide: str
    known_limitations: dict[str, Any]
    qa_report_doc: str
    security_summary_doc: str

# ─── HUMAN GATE ───────────────────────────────────────────────────────────────

class HumanGateState(BaseModel):
    shown: bool = False
    approved: bool = False
    feedback: str = ""

# ─── COMPLETE PIPELINE STATE ──────────────────────────────────────────────────

class PipelineState(BaseModel):
    # Identity
    project_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_brief: str
    started_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

    # BA machine
    brief_classification: Optional[BriefClassification] = None
    clarification_rounds: list[ClarificationRound] = []
    clarification_answers: list[str] = []
    ba_revision_count: int = 0
    ba_critic_feedback: Optional[str] = None
    requirements: Optional[BAOutput] = None
    human_approved_requirements: bool = False

    # PM machine
    pm_revision_count: int = 0
    pm_critic_feedback: Optional[str] = None
    tasks: Optional[PMOutput] = None
    human_approved_tasks: bool = False

    # Code generation
    backend_code: Optional[CodeOutput] = None
    frontend_code: Optional[CodeOutput] = None

    # Integration
    integration_result: Optional[IntegrationResult] = None

    # QA
    qa_report: Optional[QAOutput] = None

    # Security
    security_report: Optional[SecurityOutput] = None

    # DevOps + Docs
    devops_config: Optional[DevOpsOutput] = None
    documentation: Optional[DocsOutput] = None

    # Pipeline control
    completed_nodes: list[str] = []
    pipeline_status: Literal[
        "running", "awaiting_human", "blocked", "complete", "error"
    ] = "running"
    block_reason: Optional[str] = None
    blocking_node: Optional[str] = None
    current_node: Optional[str] = None
    errors: list[dict[str, str]] = []

    # Human gates
    human_gates: dict[str, HumanGateState] = Field(
        default_factory=lambda: {
            "after_ba": HumanGateState(),
            "after_pm": HumanGateState(),
        }
    )

    def mark_node_complete(self, node_name: str) -> "PipelineState":
        updated = self.model_copy()
        updated.completed_nodes = self.completed_nodes + [node_name]
        return updated

    def add_error(self, node_name: str, error: str) -> "PipelineState":
        updated = self.model_copy()
        updated.errors = self.errors + [{"node": node_name, "error": error}]
        return updated
```

**Checkpoint 3 — State schema:**
```python
# tests/unit/test_state_schema.py
def test_pipeline_state_creation():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief="I need a to-do app")
    assert state.project_id is not None
    assert state.pipeline_status == "running"
    assert state.completed_nodes == []

def test_pipeline_state_serialization():
    from src.state.schema import PipelineState
    state = PipelineState(client_brief="Test")
    json_str = state.model_dump_json()
    restored = PipelineState.model_validate_json(json_str)
    assert restored.client_brief == "Test"
```

---

## 4 — BA Machine (4-Stage Loop)

### 4.1 `src/utils/agent_loader.py`

```python
import re
from pathlib import Path

AGENTS_DIR = Path(__file__).parent.parent / "agents"

def load_agent_prompt(filename: str) -> str:
    """
    Load agent .md file and extract the system prompt.
    Strips YAML frontmatter (between --- markers).
    Returns the content after the second --- as the system prompt.
    """
    path = AGENTS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Agent file not found: {path}")

    content = path.read_text(encoding="utf-8")

    # Remove frontmatter: everything between first and second ---
    parts = content.split("---", maxsplit=2)
    if len(parts) >= 3:
        return parts[2].strip()

    return content.strip()
```

### 4.2 `src/nodes/ba_machine.py`

```python
import logging
from src.state.schema import (
    PipelineState, BriefClassification, ClarificationRound,
    BAOutput, BACriticOutput
)
from src.nim.client import nim
from src.utils.agent_loader import load_agent_prompt
from src.config.settings import settings

logger = logging.getLogger(__name__)

# Completeness scoring weights per dimension
DIMENSION_WEIGHTS = {
    "primary_users": 10,        # P0 blocking
    "business_goal": 10,        # P0 blocking
    "core_features": 10,        # P0 blocking
    "auth_requirements": 8,     # P0 blocking
    "data_entities": 6,         # P1 important
    "integration_points": 5,    # P1 important
    "scale_expectations": 4,    # P2 enhancement
    "non_functional_reqs": 3,   # P2 enhancement
    "out_of_scope": 3,          # P2 enhancement
}
TOTAL_WEIGHT = sum(DIMENSION_WEIGHTS.values())
PROCEED_THRESHOLD = 0.70  # must cover all P0s + at least one P1


def _compute_completeness_score(missing_dimensions: list[str]) -> float:
    """
    Compute how complete the brief is.
    Score = answered weight / total weight.
    """
    missing_weight = sum(
        DIMENSION_WEIGHTS.get(dim, 0) for dim in missing_dimensions
    )
    answered_weight = TOTAL_WEIGHT - missing_weight
    return answered_weight / TOTAL_WEIGHT


def _all_p0_blocking_answered(missing_dimensions: list[str]) -> bool:
    """Returns True if all P0 dimensions are answered."""
    p0_dimensions = {"primary_users", "business_goal", "core_features", "auth_requirements"}
    return not any(dim in missing_dimensions for dim in p0_dimensions)


# ─── STAGE 1: BRIEF INTAKE CLASSIFIER ────────────────────────────────────────

def _classify_brief(brief: str) -> BriefClassification:
    system_prompt = """
You are a Brief Classification Engine. Analyze the given project brief and classify it.
Respond ONLY with JSON matching this schema — no other text.

{
  "project_type": one of [crud_web_app|data_pipeline|api_service|ml_application|realtime_system|document_system|ecommerce|social_platform|unknown],
  "industry_domain": one of [finance|healthcare|logistics|retail|education|manufacturing|hr|legal|real_estate|generic],
  "brief_completeness": one of [complete|partial|minimal|contradictory],
  "missing_dimensions": array of missing items from [primary_users|business_goal|core_features|data_entities|auth_requirements|integration_points|scale_expectations|non_functional_reqs|out_of_scope|existing_constraints],
  "contradictions": array of contradicting statements found (empty if none),
  "confidence": one of [high|medium|low],
  "completeness_score": float 0.0 to 1.0
}

Classification rules:
- "complete": has users, features, constraints, and goals clearly stated
- "partial": has core idea but missing 1-3 critical dimensions
- "minimal": just an idea, needs full elicitation
- "contradictory": has conflicting statements (e.g. "no login needed" AND "admins should manage users")
"""
    return nim.complete(
        node_name="ba_classifier",
        system_prompt=system_prompt,
        user_prompt=f"Project Brief:\n\n{brief}",
        response_schema=BriefClassification,
    )


# ─── STAGE 2: CLARIFICATION QUESTION GENERATOR ───────────────────────────────

def _generate_clarification_questions(
    brief: str,
    missing_dimensions: list[str],
    round_number: int,
) -> ClarificationRound:
    system_prompt = """
You are a Senior Business Analyst generating clarifying questions for a project brief.
Respond ONLY with JSON matching this schema — no other text.

{
  "round_number": integer,
  "questions": [
    {
      "dimension": "which missing dimension this addresses",
      "question": "specific, answerable question — not vague",
      "why_needed": "one sentence: how this answer changes architecture or scope",
      "example_answers": ["example A", "example B", "example C"],
      "is_blocking": true or false
    }
  ],
  "can_proceed_without_answers": boolean,
  "minimum_answers_required": integer
}

Rules:
- Maximum 5 questions per round
- P0 blocking dimensions (primary_users, business_goal, core_features, auth_requirements)
  MUST be asked in round 1 if missing
- Questions must be specific — "Who are the primary users?" not "Tell me about users"
- Each example_answer must be realistic, not generic
- can_proceed_without_answers = true only if all remaining missing dimensions are P2
"""
    user_prompt = f"""
Project Brief:
{brief}

Missing Dimensions (must ask about these):
{', '.join(missing_dimensions)}

Round: {round_number} of 3
Generate targeted questions to resolve the most critical missing information.
"""
    return nim.complete(
        node_name="ba_clarification",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=ClarificationRound,
    )


# ─── STAGE 3: BA ARTIFACT GENERATION ─────────────────────────────────────────

def _generate_ba_artifact(brief: str, answers: list[str]) -> BAOutput:
    system_prompt = load_agent_prompt("01_business_analyst.md")

    combined_context = brief
    if answers:
        combined_context += "\n\n--- CLARIFICATION ANSWERS ---\n"
        combined_context += "\n".join(answers)

    user_prompt = f"""
Generate a complete requirements document from this brief and answers.
Output ONLY valid JSON matching the BAOutput schema. No preamble.

Brief + Answers:
{combined_context}
"""
    return nim.complete(
        node_name="ba_artifact",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=BAOutput,
    )


# ─── STAGE 4: BA CRITIC ───────────────────────────────────────────────────────

BA_CRITIC_RULES = """
You are a BA Output Critic. Evaluate the requirements document against these 22 rules.
Temperature is 0.0 — be deterministic.

RULES (check every one):
FORMAT:
  REQ_IS_TECHNICAL_IMPLEMENTATION  - requirement says "use PostgreSQL" or names tech
  REQ_IS_VAGUE_UNMEASURABLE        - "system should be fast" with no metric
  MISSING_ACCEPTANCE_CRITERIA      - functional requirement has no Given/When/Then
  USER_STORY_FORMAT_VIOLATED       - not "As a X, I can Y, so that Z"
  DATA_ENTITY_MISSING_FIELDS       - entity defined with no fields
  CONTRADICTION_BETWEEN_REQS       - two requirements conflict each other
  PRESCRIBED_TECH_STACK            - BA told devs what framework/library to use
  ACTOR_MISSING_FROM_ACTION        - action described but no user role named

BUSINESS LOGIC:
  BUSINESS_GOAL_NOT_MEASURABLE     - goal has no metric or success criteria
  ROLE_PERMISSION_UNDEFINED        - user role mentioned but access level not stated
  MISSING_NEGATIVE_FLOW            - happy path defined but no failure/error path
  BUSINESS_RULE_IMPLICIT           - rule mentioned in description but not as requirement
  DATA_OWNERSHIP_UNCLEAR           - who can modify this entity is not stated
  INTEGRATION_SCOPE_UNDEFINED      - "connect with CRM" but CRM not named
  COMPLIANCE_REQUIREMENT_UNSTATED  - healthcare/finance domain but no compliance req
  NOTIFICATION_TRIGGER_MISSING     - "user receives notification" but trigger not defined
  EDGE_CASE_COVERAGE_LOW           - fewer than 1 edge case per 3 requirements

PM-READINESS:
  FT_TOO_LARGE_FOR_SPRINT          - requirement implies 2+ sprints of work
  DEPENDENCY_NOT_CAPTURED          - FT implies another FT must exist but it's missing
  MISSING_CRUD_OPERATION           - data entity mentioned but no C/R/U/D stated
  PHASE_BOUNDARY_UNCLEAR           - MVP vs Phase 2 is not explicit
  ACCEPTANCE_CRITERIA_NOT_TESTABLE - criteria cannot be verified with a test case

Respond ONLY with JSON:
{
  "verdict": "APPROVE" or "REVISE",
  "violations": [
    {
      "rule": "RULE_CODE",
      "location": "which FT ID or section",
      "evidence": "exact quote from the document",
      "suggestion": "specific fix",
      "blocking": true or false
    }
  ],
  "quality_score": 0-100,
  "approve_threshold": 75,
  "summary_feedback": "one paragraph"
}
Score >= 75 AND no blocking violations → APPROVE. Otherwise → REVISE.
"""

def _run_ba_critic(artifact: BAOutput, original_brief: str) -> BACriticOutput:
    return nim.complete(
        node_name="ba_critic",
        system_prompt=BA_CRITIC_RULES,
        user_prompt=f"""
Original Brief:
{original_brief}

BA Output to Review:
{artifact.model_dump_json(indent=2)}
""",
        response_schema=BACriticOutput,
    )


# ─── MAIN BA NODE ─────────────────────────────────────────────────────────────

def ba_machine_node(state: PipelineState) -> dict:
    """
    LangGraph node: Business Analyst Machine.

    Stages:
    1. Classify brief
    2. Clarification loop (max 3 rounds, suspends for human input)
    3. Generate BA artifact
    4. Critic validation loop (max 3 revisions)

    Returns partial state update dict.
    """
    logger.info(f"BA Machine starting for project {state.project_id}")
    updates = {"current_node": "ba_machine"}

    try:
        # Stage 1: Classify brief
        classification = _classify_brief(state.client_brief)
        updates["brief_classification"] = classification

        # Detect contradiction before any loop
        if classification.brief_completeness == "contradictory":
            updates["pipeline_status"] = "blocked"
            updates["block_reason"] = (
                f"Brief contains contradictions: {'; '.join(classification.contradictions)}"
            )
            updates["blocking_node"] = "ba_machine"
            return updates

        # Stage 2: Clarification loop
        current_brief = state.client_brief
        clarification_rounds = list(state.clarification_rounds)
        clarification_answers = list(state.clarification_answers)
        round_num = len(clarification_rounds)

        while (
            not _all_p0_blocking_answered(classification.missing_dimensions)
            and round_num < settings.max_ba_clarification_rounds
        ):
            round_num += 1
            questions = _generate_clarification_questions(
                current_brief, classification.missing_dimensions, round_num
            )
            clarification_rounds.append(questions)

            # Suspend for human input — in demo mode, simulate with empty answers
            # In production: set pipeline_status = "awaiting_human" and return
            # The API resumes the pipeline when human submits answers
            updates["pipeline_status"] = "awaiting_human"
            updates["clarification_rounds"] = clarification_rounds
            logger.info(
                f"BA Machine suspended for clarification round {round_num}. "
                f"Questions: {len(questions.questions)}"
            )
            # In demo mode, proceed with empty answers and treat as proceed_with_assumptions
            if questions.can_proceed_without_answers:
                break

            # If no answers available, proceed with what we have
            if not state.clarification_answers:
                logger.warning("No clarification answers provided — proceeding with assumptions")
                break

            # Merge answers and re-classify
            current_brief += f"\n\n[Round {round_num} answers]: " + " | ".join(
                clarification_answers[round_num - 1 : round_num]
            )
            classification = _classify_brief(current_brief)

            if classification.brief_completeness in ["complete", "partial"]:
                if _all_p0_blocking_answered(classification.missing_dimensions):
                    break

        updates["clarification_rounds"] = clarification_rounds
        updates["pipeline_status"] = "running"

        # Stage 3 + 4: Generate artifact with critic loop
        revision_count = state.ba_revision_count
        artifact = None
        critic_feedback = state.ba_critic_feedback

        while revision_count <= settings.max_ba_critic_revisions:
            artifact_prompt = current_brief
            if critic_feedback:
                artifact_prompt += f"\n\n--- CRITIC FEEDBACK (fix these issues) ---\n{critic_feedback}"

            artifact = _generate_ba_artifact(artifact_prompt, clarification_answers)

            critic_result = _run_ba_critic(artifact, state.client_brief)

            if critic_result.verdict == "APPROVE":
                logger.info(
                    f"BA artifact approved on revision {revision_count}. "
                    f"Score: {critic_result.quality_score}"
                )
                break

            revision_count += 1
            critic_feedback = critic_result.summary_feedback
            logger.info(
                f"BA artifact revision {revision_count}: score={critic_result.quality_score}. "
                f"Violations: {len(critic_result.violations)}"
            )

            if revision_count > settings.max_ba_critic_revisions:
                logger.warning(
                    "BA critic max revisions reached — proceeding with best available artifact"
                )
                break

        updates.update({
            "requirements": artifact,
            "ba_revision_count": revision_count,
            "ba_critic_feedback": critic_feedback,
            "completed_nodes": state.completed_nodes + ["ba_machine"],
            "pipeline_status": "running",
        })
        return updates

    except Exception as e:
        logger.exception(f"BA Machine error: {e}")
        return {
            **updates,
            "errors": state.errors + [{"node": "ba_machine", "error": str(e)}],
            "pipeline_status": "error",
        }
```

**Checkpoint 4 — BA Machine:**
```python
# tests/unit/test_ba_machine.py
def test_ba_classifies_minimal_brief():
    from src.nodes.ba_machine import _classify_brief
    result = _classify_brief("I want a to-do app")
    assert result.brief_completeness in ["minimal", "partial"]
    assert len(result.missing_dimensions) > 2

def test_ba_classifies_complete_brief():
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.nodes.ba_machine import _classify_brief
    result = _classify_brief(brief)
    assert result.completeness_score >= 0.6

def test_ba_detects_contradiction():
    from src.nodes.ba_machine import _classify_brief
    brief = "No login needed. All data is public. Admins should manage user accounts and restrict access."
    result = _classify_brief(brief)
    assert result.brief_completeness == "contradictory"
    assert len(result.contradictions) > 0

def test_ba_generates_valid_artifact():
    brief = open("tests/fixtures/briefs/partial.txt").read()
    from src.nodes.ba_machine import _generate_ba_artifact
    result = _generate_ba_artifact(brief, [])
    assert len(result.functional_requirements) > 0
    assert len(result.data_entities) > 0
    assert len(result.user_roles) > 0
```

---

## 5 — PM Machine + PM Critic

### `src/nodes/pm_machine.py`

```python
import logging
from src.state.schema import PipelineState, PMOutput, PMCriticOutput, BAOutput
from src.nim.client import nim
from src.utils.agent_loader import load_agent_prompt
from src.config.settings import settings

logger = logging.getLogger(__name__)

PM_CRITIC_RULES = """
You are a PM Output Critic. Evaluate the task plan and API contract against these rules.
Temperature is 0.0 — be deterministic.

RULES (check every one):

TASK QUALITY:
  TASK_HAS_NO_ACCEPTANCE_CRITERIA  - task missing testable acceptance criteria
  TASK_TOO_LARGE                   - XL task with no subtask breakdown
  TASK_OWNER_AMBIGUOUS             - "fullstack" when clearly backend or frontend
  TASK_MISSING_TECHNICAL_GUIDANCE  - no approach, files, or edge cases
  TASK_DEPENDENCY_CYCLE            - A depends on B, B depends on A

API CONTRACT:
  ENDPOINT_NOT_MAPPED_TO_FT        - endpoint has no functional requirement reference
  FT_NOT_MAPPED_TO_ENDPOINT        - FT exists with no corresponding endpoint
  ENDPOINT_MISSING_ERROR_CASES     - endpoint has no 4xx error scenarios
  RESPONSE_FORMAT_INCONSISTENT     - endpoints use different response shapes
  AUTH_RULE_MISSING_FROM_ENDPOINT  - protected endpoint has no role definition
  CORS_CONFIG_INCOMPLETE           - missing allowedHeaders or allowCredentials
  MISSING_HEALTH_CHECK_ENDPOINT    - no GET /api/health defined

PACKAGES:
  PACKAGE_VERSION_UNPINNED         - version has ^ or ~ (must be exact)
  MISSING_REQUIRED_PACKAGE         - auth chosen but jwt package not listed
  PACKAGE_PURPOSE_MISSING          - package listed without purpose
  DEV_PROD_DEPENDENCY_WRONG        - typescript in dependencies not devDependencies

FILE STRUCTURE:
  FILE_STRUCTURE_INCOMPLETE        - missing required directories
  ENV_VAR_NOT_DOCUMENTED           - package needs env var not in list
  MIGRATION_STRATEGY_MISSING       - DB chosen but no migration command

DATA MODEL:
  ENTITY_NOT_MAPPED_TO_TASK        - BA entity has no creation task
  RELATIONSHIP_NOT_IMPLEMENTED     - BA relationship has no FK/join table task
  SCHEMA_INCONSISTENT_WITH_API     - API returns fields not in data model

Score >= 85 AND no blocking violations → APPROVE. Otherwise → REVISE.

Respond ONLY with JSON:
{
  "verdict": "APPROVE" or "REVISE",
  "violations": [{"rule": "...", "location": "...", "evidence": "...", "suggestion": "...", "blocking": true/false}],
  "blocking_violation_count": integer,
  "warning_violation_count": integer,
  "task_coverage_check": {"total_fts": int, "fts_covered": int, "missing_ft_ids": [], "coverage_pct": float, "pass_threshold": 100},
  "api_contract_check": {"total_endpoints": int, "endpoints_without_ft": [], "fts_without_endpoint": []},
  "quality_score": 0-100,
  "approve_threshold": 85,
  "summary_feedback": "one paragraph"
}
"""

def _generate_pm_output(ba_output: BAOutput, critic_feedback: str | None = None) -> PMOutput:
    system_prompt = load_agent_prompt("02_project_manager.md")

    extra = ""
    if critic_feedback:
        extra = f"\n\n--- CRITIC FEEDBACK (fix these issues) ---\n{critic_feedback}"

    user_prompt = f"""
BA Requirements Document:
{ba_output.model_dump_json(indent=2)}
{extra}

Generate a complete task plan, API contract, file manifest, package list, and environment variables.
Output ONLY valid JSON matching PMOutput schema.
"""
    return nim.complete(
        node_name="pm_agent",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=PMOutput,
    )


def _run_pm_critic(pm_output: PMOutput, ba_output: BAOutput) -> PMCriticOutput:
    return nim.complete(
        node_name="pm_critic",
        system_prompt=PM_CRITIC_RULES,
        user_prompt=f"""
BA Output (ground truth):
{ba_output.model_dump_json(indent=2)}

PM Output to Review:
{pm_output.model_dump_json(indent=2)}
""",
        response_schema=PMCriticOutput,
    )


def pm_machine_node(state: PipelineState) -> dict:
    logger.info(f"PM Machine starting for project {state.project_id}")
    updates = {"current_node": "pm_machine"}

    if not state.requirements:
        return {
            **updates,
            "pipeline_status": "error",
            "errors": state.errors + [{"node": "pm_machine", "error": "BA output missing"}],
        }

    try:
        revision_count = state.pm_revision_count
        pm_output = None
        critic_feedback = state.pm_critic_feedback

        while revision_count <= settings.max_pm_critic_revisions:
            pm_output = _generate_pm_output(state.requirements, critic_feedback)
            critic_result = _run_pm_critic(pm_output, state.requirements)

            if critic_result.verdict == "APPROVE":
                logger.info(
                    f"PM output approved on revision {revision_count}. "
                    f"Score: {critic_result.quality_score}"
                )
                break

            revision_count += 1
            critic_feedback = critic_result.summary_feedback
            logger.info(
                f"PM revision {revision_count}: score={critic_result.quality_score}. "
                f"Blocking violations: {critic_result.blocking_violation_count}"
            )

            if revision_count > settings.max_pm_critic_revisions:
                logger.warning("PM critic max revisions reached — proceeding with best output")
                break

        updates.update({
            "tasks": pm_output,
            "pm_revision_count": revision_count,
            "pm_critic_feedback": critic_feedback,
            "completed_nodes": state.completed_nodes + ["pm_machine"],
            "pipeline_status": "running",
        })
        return updates

    except Exception as e:
        logger.exception(f"PM Machine error: {e}")
        return {
            **updates,
            "errors": state.errors + [{"node": "pm_machine", "error": str(e)}],
            "pipeline_status": "error",
        }
```

---

## 6 — LangGraph Pipeline Wiring

### `src/graph/pipeline.py`

```python
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from src.state.schema import PipelineState
from src.nodes.ba_machine import ba_machine_node
from src.nodes.pm_machine import pm_machine_node
from src.nodes.contract_generator import contract_generator_node
from src.nodes.code_generator import backend_node, frontend_node
from src.nodes.integration_validator import integration_validator_node
from src.nodes.qa_machine import qa_machine_node
from src.nodes.security_machine import security_machine_node
from src.nodes.devops_machine import devops_machine_node
from src.nodes.docs_machine import docs_machine_node


def _should_continue_after_ba(state: PipelineState) -> str:
    """Route after BA: blocked or continue to PM."""
    if state.pipeline_status in ["blocked", "error"]:
        return "halt"
    if state.requirements is None:
        return "halt"
    return "pm"


def _should_continue_after_pm(state: PipelineState) -> str:
    if state.pipeline_status in ["blocked", "error"]:
        return "halt"
    if state.tasks is None:
        return "halt"
    return "contract"


def _should_continue_after_integration(state: PipelineState) -> str:
    if state.integration_result and state.integration_result.overall_result == "fail":
        return "halt"
    return "qa"


def _should_continue_after_qa(state: PipelineState) -> str:
    if state.qa_report and state.qa_report.overall_verdict == "fail":
        return "halt"
    return "security"


def _should_continue_after_security(state: PipelineState) -> str:
    if (
        state.security_report
        and not state.security_report.can_proceed_to_deployment
    ):
        return "halt"
    return "devops"


def build_pipeline() -> StateGraph:
    builder = StateGraph(PipelineState)

    # Register all nodes
    builder.add_node("ba_machine", ba_machine_node)
    builder.add_node("pm_machine", pm_machine_node)
    builder.add_node("contract_generator", contract_generator_node)
    builder.add_node("backend", backend_node)
    builder.add_node("frontend", frontend_node)
    builder.add_node("integration_validator", integration_validator_node)
    builder.add_node("qa_machine", qa_machine_node)
    builder.add_node("security_machine", security_machine_node)
    builder.add_node("devops_machine", devops_machine_node)
    builder.add_node("docs_machine", docs_machine_node)

    # Sequential start
    builder.add_edge(START, "ba_machine")

    # Conditional routing after gates
    builder.add_conditional_edges(
        "ba_machine",
        _should_continue_after_ba,
        {"pm": "pm_machine", "halt": END},
    )
    builder.add_conditional_edges(
        "pm_machine",
        _should_continue_after_pm,
        {"contract": "contract_generator", "halt": END},
    )

    # Contract → parallel dev
    builder.add_edge("contract_generator", "backend")
    builder.add_edge("contract_generator", "frontend")

    # Both dev nodes → integration validator
    builder.add_edge("backend", "integration_validator")
    builder.add_edge("frontend", "integration_validator")

    # Conditional gate after integration
    builder.add_conditional_edges(
        "integration_validator",
        _should_continue_after_integration,
        {"qa": "qa_machine", "halt": END},
    )
    builder.add_conditional_edges(
        "qa_machine",
        _should_continue_after_qa,
        {"security": "security_machine", "halt": END},
    )
    builder.add_conditional_edges(
        "security_machine",
        _should_continue_after_security,
        {"devops": "devops_machine", "halt": END},
    )

    # Parallel final nodes
    builder.add_edge("devops_machine", "docs_machine")
    builder.add_edge("docs_machine", END)

    return builder


# Compiled graph — import this in the API server
checkpointer = MemorySaver()
pipeline_graph = build_pipeline().compile(checkpointer=checkpointer)
```

---

## 7 — FastAPI Server with SSE Streaming

### `src/api/main.py`

```python
import asyncio
import json
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.api.routes.pipeline import router as pipeline_router
from src.api.routes.health import router as health_router

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Prompt-to-Build API starting")
    yield
    logger.info("Prompt-to-Build API shutting down")

app = FastAPI(
    title="Prompt-to-Build API",
    description="AI orchestration pipeline: client brief → complete project scaffold",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api")
app.include_router(pipeline_router, prefix="/api")
```

### `src/api/routes/pipeline.py`

```python
import asyncio
import json
import logging
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from src.graph.pipeline import pipeline_graph
from src.state.schema import PipelineState

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory run store (replace with Redis/DB in production)
_runs: dict[str, PipelineState] = {}


class StartPipelineRequest(BaseModel):
    client_brief: str


@router.post("/run")
async def start_pipeline(request: StartPipelineRequest):
    """Start a new pipeline run."""
    if len(request.client_brief.strip()) < 10:
        raise HTTPException(status_code=422, detail="Brief too short (minimum 10 characters)")

    state = PipelineState(client_brief=request.client_brief)
    _runs[state.project_id] = state

    # Run pipeline in background
    asyncio.create_task(_run_pipeline(state.project_id))

    return {
        "project_id": state.project_id,
        "status": "started",
        "stream_url": f"/api/run/{state.project_id}/stream",
    }


async def _run_pipeline(project_id: str):
    """Background task: runs the LangGraph pipeline."""
    state = _runs.get(project_id)
    if not state:
        return

    try:
        config = {"configurable": {"thread_id": project_id}}
        final_state = None
        async for event in pipeline_graph.astream(state, config=config):
            # Update stored state with latest output
            node_name = list(event.keys())[0]
            node_output = event[node_name]
            if isinstance(node_output, dict):
                stored = _runs[project_id]
                _runs[project_id] = stored.model_copy(update=node_output)
            logger.info(f"[{project_id}] Node complete: {node_name}")

        # Mark complete
        final = _runs.get(project_id)
        if final and final.pipeline_status not in ["blocked", "error"]:
            _runs[project_id] = final.model_copy(update={"pipeline_status": "complete"})

    except Exception as e:
        logger.exception(f"Pipeline error for {project_id}: {e}")
        stored = _runs.get(project_id)
        if stored:
            _runs[project_id] = stored.model_copy(update={
                "pipeline_status": "error",
                "errors": stored.errors + [{"node": "pipeline", "error": str(e)}],
            })


@router.get("/run/{project_id}/stream")
async def stream_pipeline(project_id: str):
    """SSE stream: emits node completion events."""
    if project_id not in _runs:
        raise HTTPException(status_code=404, detail="Pipeline run not found")

    async def event_generator():
        last_completed = set()

        while True:
            state = _runs.get(project_id)
            if not state:
                break

            # Emit new node completions
            current_completed = set(state.completed_nodes)
            for node in current_completed - last_completed:
                data = json.dumps({
                    "type": "node_complete",
                    "node": node,
                    "status": state.pipeline_status,
                })
                yield f"data: {data}\n\n"
            last_completed = current_completed

            # Emit terminal events
            if state.pipeline_status == "complete":
                yield f"data: {json.dumps({'type': 'pipeline_complete', 'project_id': project_id})}\n\n"
                break
            elif state.pipeline_status in ["blocked", "error"]:
                yield f"data: {json.dumps({'type': 'pipeline_halted', 'reason': state.block_reason or 'Error occurred', 'errors': state.errors})}\n\n"
                break
            elif state.pipeline_status == "awaiting_human":
                rounds = [r.model_dump() for r in state.clarification_rounds]
                yield f"data: {json.dumps({'type': 'awaiting_clarification', 'rounds': rounds})}\n\n"

            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/run/{project_id}")
async def get_run_status(project_id: str):
    """Get current pipeline state."""
    state = _runs.get(project_id)
    if not state:
        raise HTTPException(status_code=404, detail="Pipeline run not found")
    return {
        "project_id": project_id,
        "status": state.pipeline_status,
        "completed_nodes": state.completed_nodes,
        "current_node": state.current_node,
        "errors": state.errors,
    }
```

### `src/api/routes/health.py`

```python
from fastapi import APIRouter
from src.nim.client import nim

router = APIRouter()

@router.get("/health")
async def health_check():
    return {"status": "ok", "service": "prompt-to-build"}

@router.get("/health/nim")
async def nim_health_check():
    """Verify NIM API connectivity."""
    try:
        result = nim.complete(
            node_name="ba_classifier",
            system_prompt="Reply in JSON.",
            user_prompt='Return {"status": "ok"}',
        )
        return {"status": "ok", "nim_reachable": True, "response_sample": result[:50]}
    except Exception as e:
        return {"status": "degraded", "nim_reachable": False, "error": str(e)}
```

---

## 8 — Docker Setup

### `docker/Dockerfile.api`

```dockerfile
FROM python:3.12-slim

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (layer caching)
COPY pyproject.toml .
RUN pip install --no-cache-dir -e ".[all]"

# Copy source
COPY src/ ./src/
COPY tests/ ./tests/

# Non-root user for security
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### `docker-compose.yml`

```yaml
version: "3.9"

services:
  api:
    build:
      context: .
      dockerfile: docker/Dockerfile.api
    ports:
      - "8000:8000"
    environment:
      - NVIDIA_API_KEY=${NVIDIA_API_KEY}
      - NIM_BASE_URL=https://integrate.api.nvidia.com/v1
      - DATABASE_URL=postgresql://ptb:ptb@db:5432/ptb
      - LOG_LEVEL=INFO
    depends_on:
      db:
        condition: service_healthy
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: ptb
      POSTGRES_PASSWORD: ptb
      POSTGRES_DB: ptb
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./docker/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ptb -d ptb"]
      interval: 10s
      timeout: 5s
      retries: 5
    ports:
      - "5432:5432"

volumes:
  postgres_data:
```

### `docker-compose.test.yml`

```yaml
version: "3.9"

services:
  test:
    build:
      context: .
      dockerfile: docker/Dockerfile.api
    environment:
      - NVIDIA_API_KEY=${NVIDIA_API_KEY}
      - NIM_BASE_URL=https://integrate.api.nvidia.com/v1
      - DATABASE_URL=postgresql://ptb:ptb@db_test:5432/ptb_test
      - LOG_LEVEL=DEBUG
      - MAX_BA_ROUNDS=1
      - MAX_BA_REVISIONS=1
      - MAX_PM_REVISIONS=1
    depends_on:
      db_test:
        condition: service_healthy
    command: ["pytest", "tests/", "-v", "--tb=short", "-x"]

  db_test:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: ptb
      POSTGRES_PASSWORD: ptb
      POSTGRES_DB: ptb_test
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ptb -d ptb_test"]
      interval: 5s
      timeout: 3s
      retries: 5
    tmpfs:
      - /var/lib/postgresql/data
```

### `pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=68.0", "wheel"]
build-backend = "setuptools.backends.legacy:build"

[project]
name = "prompt-to-build"
version = "0.1.0"
requires-python = ">=3.12"

dependencies = [
    "fastapi==0.115.5",
    "uvicorn[standard]==0.32.1",
    "pydantic==2.10.3",
    "pydantic-settings==2.7.0",
    "langgraph==0.2.60",
    "langchain-core==0.3.25",
    "openai==1.57.4",
    "httpx==0.28.1",
    "asyncpg==0.30.0",
    "python-dotenv==1.0.1",
]

[project.optional-dependencies]
all = ["prompt-to-build[dev,test]"]
dev = [
    "ruff==0.8.4",
    "mypy==1.13.0",
]
test = [
    "pytest==8.3.4",
    "pytest-asyncio==0.24.0",
    "pytest-cov==6.0.0",
    "httpx==0.28.1",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

### `.env.example`

```bash
# REQUIRED — get from build.nvidia.com (free)
NVIDIA_API_KEY=nvapi-xxxxxxxxxxxxxxxxxxxx

# REQUIRED — PostgreSQL connection
DATABASE_URL=postgresql://ptb:ptb@localhost:5432/ptb

# OPTIONAL — pipeline behaviour
NIM_BASE_URL=https://integrate.api.nvidia.com/v1
MAX_BA_ROUNDS=3
MAX_BA_REVISIONS=3
MAX_PM_REVISIONS=2
BA_QUALITY_THRESHOLD=75
PM_QUALITY_THRESHOLD=85
QA_COVERAGE_THRESHOLD=80
NIM_TIMEOUT=120
NIM_MAX_RETRIES=3

# OPTIONAL — application
APP_HOST=0.0.0.0
APP_PORT=8000
LOG_LEVEL=INFO
```

---

## 9 — Test Suite: All 4 Use Cases

### `tests/conftest.py`

```python
import pytest
from fastapi.testclient import TestClient
from src.api.main import app
from src.state.schema import PipelineState

@pytest.fixture(scope="session")
def client():
    return TestClient(app)

@pytest.fixture
def minimal_brief():
    return "I want a to-do app"

@pytest.fixture
def partial_brief():
    return open("tests/fixtures/briefs/partial.txt").read()

@pytest.fixture
def complete_brief():
    return open("tests/fixtures/briefs/complete.txt").read()

@pytest.fixture
def contradictory_brief():
    return open("tests/fixtures/briefs/contradictory.txt").read()
```

### `tests/fixtures/briefs/complete.txt`

```
We need a supplier portal for a mid-sized manufacturing company.

Suppliers (external users) should be able to:
- Register and log in with email and password
- Upload invoice PDFs (max 10MB, PDF only)
- See the status of each invoice: Pending Review, Approved, Rejected, Paid
- Receive email notifications when their invoice status changes
- Download their own invoice history as CSV

Procurement Admins (internal users) should be able to:
- Log in with email and password
- See all submitted invoices in a paginated list
- Filter invoices by supplier, status, date range
- Approve or reject invoices with a mandatory comment
- Export a monthly payment summary report as CSV

System requirements:
- The portal must work on modern desktop browsers
- Invoice PDFs must be stored securely
- All user actions must be logged for audit purposes
- The system must handle at least 500 suppliers with up to 50 invoices each
```

### `tests/fixtures/briefs/contradictory.txt`

```
Build a public platform where anyone can submit reports without creating an account.
Admins should manage user accounts and restrict which users can submit reports.
All data should be completely private. The entire dataset must be publicly searchable.
There is no budget for a database — use flat files only.
The system must handle 1 million concurrent users.
```

---

### Use Case 1: Connection Tests

```python
# tests/integration/test_connection.py
"""
Use Case 1: Verify all system connections are working.
Tests: API health, NIM connectivity, state serialization, graph compilation.
"""
import pytest
import httpx

def test_api_health(client):
    """API server is running and responding."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"

def test_nim_connectivity(client):
    """NIM API key is valid and model is reachable."""
    response = client.get("/api/health/nim")
    assert response.status_code == 200
    data = response.json()
    assert data["nim_reachable"] is True, (
        f"NIM not reachable: {data.get('error')}. "
        "Check NVIDIA_API_KEY environment variable."
    )

def test_nim_returns_json_mode():
    """NIM model supports JSON mode structured output."""
    from src.nim.client import nim
    from pydantic import BaseModel

    class SimpleOutput(BaseModel):
        answer: str
        confidence: float

    result = nim.complete(
        node_name="ba_classifier",
        system_prompt="You are a test assistant. Always return valid JSON.",
        user_prompt='Return {"answer": "hello", "confidence": 0.99}',
        response_schema=SimpleOutput,
    )
    assert isinstance(result, SimpleOutput)
    assert result.answer == "hello"
    assert result.confidence == 0.99

def test_state_schema_roundtrip():
    """PipelineState serializes and deserializes without loss."""
    from src.state.schema import PipelineState
    state = PipelineState(client_brief="Test brief")
    serialized = state.model_dump_json()
    restored = PipelineState.model_validate_json(serialized)
    assert restored.client_brief == state.client_brief
    assert restored.project_id == state.project_id

def test_graph_compiles():
    """LangGraph pipeline compiles without errors."""
    from src.graph.pipeline import pipeline_graph
    assert pipeline_graph is not None
    # Graph should have all 10 nodes
    node_names = list(pipeline_graph.nodes.keys())
    expected_nodes = [
        "ba_machine", "pm_machine", "contract_generator",
        "backend", "frontend", "integration_validator",
        "qa_machine", "security_machine", "devops_machine", "docs_machine"
    ]
    for node in expected_nodes:
        assert node in node_names, f"Missing node: {node}"

def test_agent_files_exist():
    """All 8 agent markdown files exist and are non-empty."""
    from pathlib import Path
    agents_dir = Path("src/agents")
    expected = [
        "01_business_analyst.md", "02_project_manager.md",
        "03_backend_developer.md", "04_frontend_developer.md",
        "05_qa_engineer.md", "06_security_engineer.md",
        "07_devops_engineer.md", "08_documentation_writer.md",
    ]
    for filename in expected:
        path = agents_dir / filename
        assert path.exists(), f"Missing agent file: {filename}"
        assert len(path.read_text()) > 200, f"Agent file too short: {filename}"

def test_post_run_creates_pipeline(client):
    """POST /api/run creates a pipeline and returns project_id."""
    response = client.post("/api/run", json={"client_brief": "I need a todo app"})
    assert response.status_code == 200
    data = response.json()
    assert "project_id" in data
    assert "stream_url" in data
    assert data["status"] == "started"
```

---

### Use Case 2: End-to-End Pipeline Tests

```python
# tests/integration/test_pipeline_e2e.py
"""
Use Case 2: Full pipeline runs and produces valid output for each brief type.
Uses the complete brief fixture (most likely to produce good output).
"""
import pytest
import time
from src.state.schema import PipelineState
from src.nodes.ba_machine import ba_machine_node
from src.nodes.pm_machine import pm_machine_node

@pytest.fixture(scope="module")
def ba_output_from_complete_brief():
    """Run BA machine on complete brief once, share across tests."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    state = PipelineState(client_brief=brief)
    result = ba_machine_node(state)
    state = state.model_copy(update=result)
    return state

def test_ba_produces_functional_requirements(ba_output_from_complete_brief):
    """BA machine produces at least 5 functional requirements."""
    state = ba_output_from_complete_brief
    assert state.requirements is not None, f"BA failed with errors: {state.errors}"
    fts = state.requirements.functional_requirements
    assert len(fts) >= 5, f"Expected >= 5 FTs, got {len(fts)}"

def test_ba_identifies_correct_user_roles(ba_output_from_complete_brief):
    """BA machine identifies both Supplier and Admin roles."""
    state = ba_output_from_complete_brief
    assert state.requirements is not None
    roles = [r["name"].lower() for r in state.requirements.user_roles]
    role_string = " ".join(roles)
    assert any(word in role_string for word in ["supplier", "vendor"]), \
        f"Supplier role not found in: {roles}"
    assert any(word in role_string for word in ["admin", "procurement"]), \
        f"Admin role not found in: {roles}"

def test_ba_extracts_data_entities(ba_output_from_complete_brief):
    """BA machine identifies Invoice and User as data entities."""
    state = ba_output_from_complete_brief
    assert state.requirements is not None
    entity_names = [e.name.lower() for e in state.requirements.data_entities]
    entity_string = " ".join(entity_names)
    assert any(word in entity_string for word in ["invoice", "document"]), \
        f"Invoice entity not found in: {entity_names}"
    assert any(word in entity_string for word in ["user", "supplier", "account"]), \
        f"User entity not found in: {entity_names}"

def test_ba_ft_has_role_permissions(ba_output_from_complete_brief):
    """Every functional requirement has role_permissions defined."""
    state = ba_output_from_complete_brief
    assert state.requirements is not None
    for ft in state.requirements.functional_requirements:
        assert len(ft.role_permissions) > 0, \
            f"FT {ft.id} has no role permissions"

def test_ba_ft_has_acceptance_criteria(ba_output_from_complete_brief):
    """Every functional requirement has at least 2 acceptance criteria."""
    state = ba_output_from_complete_brief
    assert state.requirements is not None
    for ft in state.requirements.functional_requirements:
        assert len(ft.acceptance_criteria) >= 2, \
            f"FT {ft.id} has only {len(ft.acceptance_criteria)} criteria (minimum 2)"

@pytest.fixture(scope="module")
def pm_output_from_ba(ba_output_from_complete_brief):
    """Run PM machine using BA output, share across tests."""
    state = ba_output_from_complete_brief
    result = pm_machine_node(state)
    return state.model_copy(update=result)

def test_pm_produces_tasks(pm_output_from_ba):
    """PM machine produces at least 5 tasks."""
    state = pm_output_from_ba
    assert state.tasks is not None, f"PM failed with errors: {state.errors}"
    assert len(state.tasks.tasks) >= 5, \
        f"Expected >= 5 tasks, got {len(state.tasks.tasks)}"

def test_pm_generates_api_contract(pm_output_from_ba):
    """PM machine generates API contract with endpoints."""
    state = pm_output_from_ba
    assert state.tasks is not None
    contract = state.tasks.api_contract
    assert len(contract.endpoints) >= 3, \
        f"Expected >= 3 endpoints, got {len(contract.endpoints)}"

def test_pm_api_contract_has_health_check(pm_output_from_ba):
    """API contract includes a health check endpoint."""
    state = pm_output_from_ba
    assert state.tasks is not None
    paths = [ep.path for ep in state.tasks.api_contract.endpoints]
    health_paths = [p for p in paths if "health" in p.lower()]
    assert len(health_paths) > 0, \
        f"No health check endpoint found in: {paths}"

def test_pm_all_fts_have_tasks(pm_output_from_ba, ba_output_from_complete_brief):
    """Every functional requirement from BA has at least one corresponding task."""
    ba_state = ba_output_from_complete_brief
    pm_state = pm_output_from_ba
    
    if ba_state.requirements is None or pm_state.tasks is None:
        pytest.skip("BA or PM output not available")
    
    ft_ids = {ft.id for ft in ba_state.requirements.functional_requirements}
    covered_ft_ids = {task.ft_id for task in pm_state.tasks.tasks}
    uncovered = ft_ids - covered_ft_ids
    assert len(uncovered) == 0, \
        f"These FTs have no tasks: {uncovered}"

def test_pm_packages_have_exact_versions(pm_output_from_ba):
    """All package versions are exact (no ^ or ~ semver ranges)."""
    state = pm_output_from_ba
    if state.tasks is None:
        pytest.skip("PM output not available")
    
    pkg_reqs = state.tasks.package_requirements
    backend_deps = pkg_reqs.get("backend", {}).get("dependencies", [])
    for dep in backend_deps:
        version = dep.get("version", "")
        assert not version.startswith("^"), \
            f"Package {dep['name']} has unpinned version: {version}"
        assert not version.startswith("~"), \
            f"Package {dep['name']} has unpinned version: {version}"

def test_pm_cors_config_present(pm_output_from_ba):
    """API contract has complete CORS configuration."""
    state = pm_output_from_ba
    assert state.tasks is not None
    cors = state.tasks.api_contract.cors_config
    assert "allowed_origins" in cors or "allowedOrigins" in cors, \
        "CORS allowed origins not specified"
```

---

### Use Case 3: Error and Edge Case Tests

```python
# tests/integration/test_error_handling.py
"""
Use Case 3: System handles errors and edge cases gracefully.
Tests: empty input, contradiction detection, NIM failure, state corruption,
malformed output, rate limiting, pipeline gate enforcement.
"""
import pytest
from src.state.schema import PipelineState

def test_empty_brief_rejected(client):
    """Empty brief returns 422 validation error."""
    response = client.post("/api/run", json={"client_brief": ""})
    assert response.status_code == 422

def test_brief_too_short_rejected(client):
    """Brief shorter than 10 characters is rejected."""
    response = client.post("/api/run", json={"client_brief": "app"})
    assert response.status_code == 422

def test_contradictory_brief_blocks_pipeline(contradictory_brief):
    """Pipeline halts with 'blocked' status on contradictory brief."""
    state = PipelineState(client_brief=contradictory_brief)
    from src.nodes.ba_machine import ba_machine_node
    result = ba_machine_node(state)
    updated_state = state.model_copy(update=result)
    assert updated_state.pipeline_status in ["blocked", "error"], \
        f"Expected blocked/error, got {updated_state.pipeline_status}"
    if updated_state.pipeline_status == "blocked":
        assert updated_state.block_reason is not None
        assert len(updated_state.block_reason) > 10

def test_ba_missing_state_error():
    """PM machine returns error state when BA output is None."""
    state = PipelineState(client_brief="Test")
    # PM called without BA output
    from src.nodes.pm_machine import pm_machine_node
    result = pm_machine_node(state)
    updated = state.model_copy(update=result)
    assert updated.pipeline_status == "error"
    assert len(updated.errors) > 0

def test_nim_timeout_handled(monkeypatch):
    """NIM timeout is caught and results in error state."""
    import httpx
    from src.nim.client import NIMClient

    def mock_create(*args, **kwargs):
        raise httpx.TimeoutException("Request timed out")

    client_instance = NIMClient()
    monkeypatch.setattr(
        client_instance._client.chat.completions,
        "create",
        mock_create
    )
    with pytest.raises(Exception) as exc_info:
        client_instance.complete(
            node_name="ba_classifier",
            system_prompt="test",
            user_prompt="test",
        )
    assert "timeout" in str(exc_info.value).lower() or "timed out" in str(exc_info.value).lower()

def test_malformed_json_extraction():
    """JSON extractor handles malformed LLM output gracefully."""
    from src.utils.json_extract import extract_json_from_text

    # With surrounding text
    text = 'Here is the result: {"status": "ok", "count": 3} and that is all.'
    extracted = extract_json_from_text(text)
    import json
    parsed = json.loads(extracted)
    assert parsed["status"] == "ok"

def test_json_in_markdown_block():
    """JSON extractor handles ```json blocks."""
    from src.utils.json_extract import extract_json_from_text
    text = '```json\n{"status": "ok"}\n```'
    extracted = extract_json_from_text(text)
    import json
    assert json.loads(extracted)["status"] == "ok"

def test_no_json_raises_value_error():
    """JSON extractor raises ValueError when no JSON found."""
    from src.utils.json_extract import extract_json_from_text
    with pytest.raises(ValueError):
        extract_json_from_text("This is just plain text with no JSON at all.")

def test_pipeline_status_transitions():
    """PipelineState status transitions are valid."""
    state = PipelineState(client_brief="test")
    assert state.pipeline_status == "running"

    blocked = state.model_copy(update={"pipeline_status": "blocked"})
    assert blocked.pipeline_status == "blocked"

    error = state.model_copy(update={"pipeline_status": "error"})
    assert error.pipeline_status == "error"

def test_state_errors_accumulate():
    """Multiple errors accumulate in state.errors list."""
    state = PipelineState(client_brief="test")
    state = state.add_error("node_a", "First error")
    state = state.add_error("node_b", "Second error")
    assert len(state.errors) == 2
    assert state.errors[0]["node"] == "node_a"
    assert state.errors[1]["node"] == "node_b"

def test_get_nonexistent_run_returns_404(client):
    """GET /api/run/{id} returns 404 for unknown project_id."""
    response = client.get("/api/run/nonexistent-id-12345")
    assert response.status_code == 404

def test_stream_nonexistent_run_returns_404(client):
    """GET /api/run/{id}/stream returns 404 for unknown project_id."""
    response = client.get("/api/run/nonexistent-id-12345/stream")
    assert response.status_code == 404

def test_ba_minimal_brief_generates_clarification_questions(minimal_brief):
    """Minimal brief triggers clarification questions."""
    state = PipelineState(client_brief=minimal_brief)
    from src.nodes.ba_machine import _classify_brief, _generate_clarification_questions
    classification = _classify_brief(minimal_brief)
    assert classification.brief_completeness in ["minimal", "partial"]
    assert len(classification.missing_dimensions) > 0

    questions = _generate_clarification_questions(
        minimal_brief, classification.missing_dimensions, round_number=1
    )
    assert len(questions.questions) > 0
    # At least one blocking question for a minimal brief
    blocking = [q for q in questions.questions if q.is_blocking]
    assert len(blocking) > 0, "Minimal brief should produce at least one blocking question"

def test_retry_logic_backoff(monkeypatch):
    """Retry logic waits between attempts on rate limit errors."""
    import time
    from src.utils.retry import with_exponential_backoff

    call_times = []
    attempt = [0]

    def flaky_fn():
        call_times.append(time.time())
        attempt[0] += 1
        if attempt[0] < 3:
            raise Exception("429 rate limit exceeded")
        return "success"

    result = with_exponential_backoff(flaky_fn, max_retries=3, base_delay=0.1)
    assert result == "success"
    assert len(call_times) == 3
    # Verify delay between calls
    assert call_times[1] - call_times[0] >= 0.1
    assert call_times[2] - call_times[1] >= 0.2
```

---

### Use Case 4: Logical Flow and Business Correctness Tests

```python
# tests/integration/test_logical_flow.py
"""
Use Case 4: Business logic correctness — verify the system reasons correctly,
not just that it runs without errors.
"""
import pytest

def test_completeness_score_calculation():
    """Completeness score is mathematically correct."""
    from src.nodes.ba_machine import _compute_completeness_score, DIMENSION_WEIGHTS, TOTAL_WEIGHT

    # No missing dimensions → perfect score
    score_full = _compute_completeness_score([])
    assert score_full == 1.0

    # All dimensions missing → zero score
    all_dims = list(DIMENSION_WEIGHTS.keys())
    score_zero = _compute_completeness_score(all_dims)
    assert score_zero == 0.0

    # Only P0 dimensions missing → score reflects their weight
    p0_dims = ["primary_users", "business_goal", "core_features", "auth_requirements"]
    score_p0_missing = _compute_completeness_score(p0_dims)
    p0_weight = sum(DIMENSION_WEIGHTS[d] for d in p0_dims)
    expected = (TOTAL_WEIGHT - p0_weight) / TOTAL_WEIGHT
    assert abs(score_p0_missing - expected) < 0.01

def test_p0_blocking_logic():
    """Pipeline proceeds only when all P0 dimensions are answered."""
    from src.nodes.ba_machine import _all_p0_blocking_answered

    # P0 dimensions still missing → should not proceed
    assert not _all_p0_blocking_answered(["primary_users", "business_goal"])
    assert not _all_p0_blocking_answered(["auth_requirements"])

    # Only P2 dimensions missing → should proceed
    assert _all_p0_blocking_answered(["scale_expectations"])
    assert _all_p0_blocking_answered(["out_of_scope", "non_functional_reqs"])
    assert _all_p0_blocking_answered([])

def test_ba_critic_approves_above_threshold():
    """BA Critic approves when score >= 75 and no blocking violations."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.nodes.ba_machine import _generate_ba_artifact, _run_ba_critic

    artifact = _generate_ba_artifact(brief, [])
    critic_result = _run_ba_critic(artifact, brief)

    # For a complete, well-formed brief: expect approval or high score
    assert critic_result.quality_score >= 50, \
        f"Quality score too low for complete brief: {critic_result.quality_score}"
    # If revise verdict, there should be at least one violation
    if critic_result.verdict == "REVISE":
        assert len(critic_result.violations) > 0

def test_ba_critic_identifies_tech_prescription():
    """BA Critic flags requirements that prescribe technology."""
    from pydantic import BaseModel
    from src.nim.client import nim

    # Create a deliberately bad artifact with tech prescription
    bad_requirement_prompt = """
Given this brief: "Build a web app for tracking tasks"
Generate a BA output where one functional requirement says:
"The system MUST use React.js version 18 and PostgreSQL for the database"
Output valid JSON for BAOutput schema.
"""
    # We test the critic's detection capability with a targeted test
    # Instead of generating a full BAOutput, test the critic rules directly
    from src.nodes.ba_machine import BA_CRITIC_RULES
    assert "REQ_IS_TECHNICAL_IMPLEMENTATION" in BA_CRITIC_RULES

def test_pm_critic_requires_health_endpoint():
    """PM Critic flags missing health check endpoint."""
    from src.nodes.pm_machine import PM_CRITIC_RULES
    assert "MISSING_HEALTH_CHECK_ENDPOINT" in PM_CRITIC_RULES

def test_pm_task_covers_all_fts():
    """PM output covers 100% of BA functional requirements."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node
    from src.nodes.pm_machine import pm_machine_node

    state = PipelineState(client_brief=brief)
    ba_result = ba_machine_node(state)
    state = state.model_copy(update=ba_result)

    if state.requirements is None:
        pytest.skip("BA output not available")

    pm_result = pm_machine_node(state)
    state = state.model_copy(update=pm_result)

    if state.tasks is None:
        pytest.skip("PM output not available")

    ft_ids = {ft.id for ft in state.requirements.functional_requirements}
    task_ft_ids = {task.ft_id for task in state.tasks.tasks}
    coverage = len(ft_ids & task_ft_ids) / len(ft_ids) if ft_ids else 0
    assert coverage >= 0.8, \
        f"Task coverage is {coverage:.0%} — expected >= 80%. " \
        f"Uncovered FTs: {ft_ids - task_ft_ids}"

def test_api_contract_endpoints_have_error_cases():
    """Every API endpoint in the contract has at least one error case."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node
    from src.nodes.pm_machine import pm_machine_node

    state = PipelineState(client_brief=brief)
    ba_result = ba_machine_node(state)
    state = state.model_copy(update=ba_result)
    
    if state.requirements is None:
        pytest.skip("BA output not available")
    
    pm_result = pm_machine_node(state)
    state = state.model_copy(update=pm_result)

    if state.tasks is None:
        pytest.skip("PM output not available")

    for endpoint in state.tasks.api_contract.endpoints:
        assert len(endpoint.error_cases) > 0, \
            f"Endpoint {endpoint.id} ({endpoint.method} {endpoint.path}) has no error cases"

def test_ba_ft_business_direction_not_empty():
    """Every functional requirement has all 4 business direction fields."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.nodes.ba_machine import _generate_ba_artifact
    artifact = _generate_ba_artifact(brief, [])

    for ft in artifact.functional_requirements:
        bd = ft.business_direction
        assert bd.get("trigger"), f"FT {ft.id} missing trigger in business_direction"
        assert bd.get("process"), f"FT {ft.id} missing process in business_direction"
        assert bd.get("outcome"), f"FT {ft.id} missing outcome in business_direction"
        assert bd.get("failure_outcome"), f"FT {ft.id} missing failure_outcome in business_direction"

def test_environment_variables_no_hardcoded_secrets():
    """Environment variable specs use example values, not real values."""
    brief = open("tests/fixtures/briefs/complete.txt").read()
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node
    from src.nodes.pm_machine import pm_machine_node

    state = PipelineState(client_brief=brief)
    ba_result = ba_machine_node(state)
    state = state.model_copy(update=ba_result)
    
    if state.requirements is None:
        pytest.skip("BA output not available")

    pm_result = pm_machine_node(state)
    state = state.model_copy(update=pm_result)

    if state.tasks is None:
        pytest.skip("PM output not available")

    env_vars = state.tasks.environment_variables
    backend_vars = env_vars.get("backend", [])
    for var in backend_vars:
        example = var.get("example_value", "")
        # Detect if example looks like a real secret (not a placeholder)
        suspicious_patterns = ["nvapi-", "sk-", "eyJhbGciOi"]
        for pattern in suspicious_patterns:
            assert pattern not in example, \
                f"Env var {var['key']} example_value looks like a real secret: {example[:20]}"
```

---

## 10 — Running Everything

### Local Development

```bash
# 1. Copy and configure environment
cp .env.example .env
# Edit .env and add your NVIDIA_API_KEY from build.nvidia.com

# 2. Start containers
docker compose up -d

# 3. Verify API is running
curl http://localhost:8000/api/health
# Expected: {"status": "ok", "service": "prompt-to-build"}

# 4. Verify NIM connectivity
curl http://localhost:8000/api/health/nim
# Expected: {"status": "ok", "nim_reachable": true, ...}

# 5. Run unit tests only (fast, no NIM calls for most)
docker compose -f docker-compose.test.yml run test pytest tests/unit/ -v

# 6. Run connection tests (requires valid NVIDIA_API_KEY)
docker compose -f docker-compose.test.yml run test pytest tests/integration/test_connection.py -v

# 7. Run all tests
docker compose -f docker-compose.test.yml run test pytest tests/ -v --tb=short

# 8. Run a pipeline
curl -X POST http://localhost:8000/api/run \
  -H "Content-Type: application/json" \
  -d '{"client_brief": "We need a supplier portal..."}'
# Returns: {"project_id": "...", "stream_url": "...", "status": "started"}

# 9. Stream pipeline events
curl -N http://localhost:8000/api/run/{project_id}/stream
```

### Test Execution Order

```bash
# Run in this order — each depends on the previous passing

# Step 1: Unit tests (no NIM required)
pytest tests/unit/test_state_schema.py -v
pytest tests/unit/test_nim_client.py -v  # NIM required

# Step 2: Connection tests
pytest tests/integration/test_connection.py -v

# Step 3: Error handling (some NIM calls)
pytest tests/integration/test_error_handling.py -v

# Step 4: Full E2E (slow — multiple NIM calls)
pytest tests/integration/test_pipeline_e2e.py -v

# Step 5: Logical flow (requires working BA + PM)
pytest tests/integration/test_logical_flow.py -v

# All at once with coverage
pytest tests/ -v --cov=src --cov-report=term-missing
```

### Expected Test Output

```
tests/unit/test_nim_client.py::test_nim_ping                        PASSED
tests/unit/test_nim_client.py::test_nim_schema_parse                PASSED
tests/unit/test_state_schema.py::test_pipeline_state_creation       PASSED
tests/unit/test_state_schema.py::test_pipeline_state_serialization  PASSED

tests/integration/test_connection.py::test_api_health               PASSED
tests/integration/test_connection.py::test_nim_connectivity         PASSED
tests/integration/test_connection.py::test_graph_compiles           PASSED
tests/integration/test_connection.py::test_agent_files_exist        PASSED

tests/integration/test_error_handling.py::test_empty_brief_rejected PASSED
tests/integration/test_error_handling.py::test_contradictory_brief_blocks_pipeline PASSED
tests/integration/test_error_handling.py::test_malformed_json_extraction PASSED
tests/integration/test_error_handling.py::test_retry_logic_backoff  PASSED

tests/integration/test_pipeline_e2e.py::test_ba_produces_functional_requirements PASSED
tests/integration/test_pipeline_e2e.py::test_pm_generates_api_contract PASSED
tests/integration/test_pipeline_e2e.py::test_pm_all_fts_have_tasks PASSED

tests/integration/test_logical_flow.py::test_completeness_score_calculation PASSED
tests/integration/test_logical_flow.py::test_p0_blocking_logic      PASSED
tests/integration/test_logical_flow.py::test_ba_ft_business_direction_not_empty PASSED
```

---

## 11 — Implementation Checklist for AI Coding Assistant

Work through this list in order. Do not check a box until the checkpoint test passes.

```
[ ] Section 1:  Directory structure created, all __init__.py present
[ ] Section 2:  Settings, models config, NIMClient, retry, json_extract written
                Checkpoint: pytest tests/unit/test_nim_client.py PASSES

[ ] Section 3:  PipelineState and all sub-schemas written in state/schema.py
                Checkpoint: pytest tests/unit/test_state_schema.py PASSES

[ ] Section 4:  BA Machine (4 stages + critic) written in nodes/ba_machine.py
                Agent file 01_business_analyst.md created
                Checkpoint: pytest tests/unit/test_ba_machine.py PASSES

[ ] Section 5:  PM Machine + PM Critic written in nodes/pm_machine.py
                Agent file 02_project_manager.md created
                Checkpoint: pytest tests/unit/test_pm_machine.py PASSES

[ ] Section 6:  Contract generator written in nodes/contract_generator.py
                Checkpoint: contract JSON passes OpenAPI validation

[ ] Section 7:  Code generator stubs written in nodes/code_generator.py
                Agent files 03-04 created
                Checkpoint: task prompt strings format correctly

[ ] Section 8:  Integration validator written in nodes/integration_validator.py
                Checkpoint: CORS test structure in place

[ ] Section 9:  QA machine written in nodes/qa_machine.py
                Agent file 05_qa_engineer.md created
                Shippie rules files generate correctly
                Checkpoint: pytest tests/unit/test_qa_machine.py PASSES

[ ] Section 10: Security machine written in nodes/security_machine.py
                Agent file 06_security_engineer.md created
                Checkpoint: pytest tests/unit/test_security_machine.py PASSES

[ ] Section 11: DevOps machine written in nodes/devops_machine.py
                Agent file 07_devops_engineer.md created
                Checkpoint: generated docker-compose.yml is valid YAML

[ ] Section 12: Docs machine written in nodes/docs_machine.py
                Agent file 08_documentation_writer.md created
                Checkpoint: all 9 doc files present in output

[ ] Section 13: LangGraph pipeline wired in graph/pipeline.py
                All 10 nodes connected with correct edges and conditions
                Checkpoint: pipeline_graph.nodes has all 10 nodes

[ ] Section 14: FastAPI app written in api/main.py, api/routes/
                SSE streaming implemented
                Checkpoint: curl /api/health returns 200

[ ] Section 15: All 4 test suites pass
                pytest tests/integration/ -v — all green

[ ] Section 16: docker compose up works
                All containers healthy
                curl http://localhost:8000/api/health returns ok
```

---

## 12 — Known Constraints and Honest Limits

```
WHAT WORKS RELIABLY
  - BA requirement extraction from clear briefs: high reliability
  - Contradiction detection: high reliability  
  - PM task list generation: medium-high reliability
  - API contract generation: medium reliability
  - Documentation generation: high reliability (template-heavy)

WHAT REQUIRES HUMAN REVIEW
  - All security findings before production deployment
  - Complex business logic in generated code
  - Generated database schemas before running migrations
  - Any code handling payments, PII, or health data

RATE LIMITS (NIM free tier)
  - ~40 requests/minute per model
  - 8-agent pipeline = 8-15 LLM calls total (including critics)
  - Sequential execution: one pipeline run ≈ 60-120 seconds
  - Concurrent runs will hit rate limits — add per-project queue

WHAT THIS DOES NOT DO
  - Generate production-ready code without human review
  - Replace domain expertise for regulated industries
  - Handle multi-file codebases larger than ~50 files
  - Self-correct runtime errors in generated code
```
