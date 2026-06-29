from __future__ import annotations
from typing import Optional, Literal, Any, Union
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime, UTC
import uuid


# ── BA SCHEMAS ────────────────────────────────────────────────────────────────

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
    model_config = {"extra": "allow"}
    role: str
    can_perform: bool = True
    can_view: bool = True
    can_modify: bool = False
    can_delete: bool = False
    conditions: Optional[str] = None


class AcceptanceCriterion(BaseModel):
    model_config = {"extra": "allow"}
    given: str = ""
    when: str = ""
    then: str = ""
    is_edge_case: bool = False

    @model_validator(mode="before")
    @classmethod
    def coerce_string(cls, v):
        """Accept a plain string as the 'then' field for backwards compat."""
        if isinstance(v, str):
            return {"given": "", "when": "", "then": v, "is_edge_case": False}
        return v


class FunctionalRequirement(BaseModel):
    model_config = {"extra": "allow"}
    id: str
    # Accept either {actor, action, benefit} dict or a plain description string
    user_story: Union[dict[str, Any], str] = Field(default_factory=dict)
    # Accept either {trigger, process, outcome} dict or a plain string
    business_direction: Union[dict[str, Any], str] = Field(default_factory=dict)
    role_permissions: list[RolePermission] = Field(default_factory=list)
    acceptance_criteria: list[AcceptanceCriterion] = Field(default_factory=list)
    priority: str = "P1_should"
    complexity: str = "M"
    depends_on: list[str] = Field(default_factory=list)
    enables: list[str] = Field(default_factory=list)
    data_entities_affected: list[str] = Field(default_factory=list)
    implied_endpoints: list[str] = Field(default_factory=list)
    notification_triggered: bool = False
    notification_recipients: list[str] = Field(default_factory=list)
    compliance_note: Optional[str] = None
    testable_signal: str = ""
    # Allow model to use 'description' instead of 'user_story'
    description: Optional[str] = None

    @field_validator("acceptance_criteria", mode="before")
    @classmethod
    def coerce_ac_strings(cls, v):
        """Accept list of strings as acceptance criteria."""
        if isinstance(v, list):
            return [
                {"given": "", "when": "", "then": item, "is_edge_case": False}
                if isinstance(item, str) else item
                for item in v
            ]
        return v

    @field_validator("priority", mode="before")
    @classmethod
    def coerce_priority(cls, v):
        mapping = {"P0": "P0_must", "P1": "P1_should", "P2": "P2_could", "P3": "P3_wont",
                   "must": "P0_must", "should": "P1_should", "could": "P2_could", "wont": "P3_wont"}
        return mapping.get(str(v), v if v in {"P0_must", "P1_should", "P2_could", "P3_wont"} else "P1_should")


class DataEntityField(BaseModel):
    model_config = {"extra": "allow"}
    name: str
    type: str = "string"   # accept any type string the model produces
    required: bool = True
    unique: bool = False
    notes: Optional[str] = None


class DataEntityRelationship(BaseModel):
    model_config = {"extra": "allow"}
    target_entity: str
    type: str = "one_to_many"  # accept any relationship string
    description: str = ""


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

    @field_validator("estimated_complexity", mode="before")
    @classmethod
    def coerce_estimated_complexity(cls, v):
        """Normalize LLM complexity variants to valid Literal values."""
        v_str = str(v).lower().strip().replace("-", "").replace("_", "").replace(" ", "")
        mapping = {
            "xl": "xlarge", "extralarge": "xlarge", "xtra": "xlarge",
            "x": "xlarge", "xxl": "xlarge",
            "lg": "large", "l": "large",
            "med": "medium", "m": "medium", "mid": "medium",
            "sm": "small", "s": "small", "xs": "small",
        }
        if v_str in {"small", "medium", "large", "xlarge"}:
            return v_str
        return mapping.get(v_str, "medium")  # safe default if LLM returns garbage


class BACriticOutput(BaseModel):
    verdict: Literal["APPROVE", "REVISE"]
    violations: list[dict[str, Any]]
    quality_score: float = Field(ge=0.0, le=100.0)
    approve_threshold: int = 70
    summary_feedback: str


# ── PM SCHEMAS ────────────────────────────────────────────────────────────────

class PMTask(BaseModel):
    id: str
    ft_id: str
    title: str
    description: str
    owner: Literal["backend", "frontend", "devops", "fullstack"]
    priority: Literal["P0", "P1", "P2"]
    complexity: Literal["XS", "S", "M", "L", "XL"]
    acceptance_criteria: list[str]
    dependencies: list[str]
    technical_guidance: dict[str, Any]

    @field_validator("owner", mode="before")
    @classmethod
    def coerce_owner(cls, v):
        """Normalize LLM owner variants."""
        v_str = str(v).lower().strip().replace("-", "").replace("_", "").replace(" ", "")
        mapping = {
            "fe": "frontend", "ui": "frontend", "front": "frontend",
            "be": "backend", "back": "backend", "api": "backend",
            "full": "fullstack", "fs": "fullstack",
            "infra": "devops", "ops": "devops", "deploy": "devops",
        }
        if v_str in {"backend", "frontend", "devops", "fullstack"}:
            return v_str
        return mapping.get(v_str, "fullstack")

    @field_validator("priority", mode="before")
    @classmethod
    def coerce_pm_priority(cls, v):
        """Normalize LLM priority variants."""
        v_str = str(v).upper().strip()
        # Strip BA-style suffixes like P0_must → P0
        for prefix in ("P0", "P1", "P2"):
            if v_str.startswith(prefix):
                return prefix
        word_map = {"HIGH": "P0", "CRITICAL": "P0", "MUST": "P0",
                    "MEDIUM": "P1", "SHOULD": "P1", "NORMAL": "P1",
                    "LOW": "P2", "COULD": "P2", "NICE": "P2"}
        return word_map.get(v_str, "P1")

    @field_validator("complexity", mode="before")
    @classmethod
    def coerce_pm_complexity(cls, v):
        """Normalize LLM complexity variants."""
        v_str = str(v).upper().strip().replace("-", "").replace(" ", "")
        mapping = {
            "SMALL": "S", "XSMALL": "XS", "EXTRASMALL": "XS",
            "MEDIUM": "M", "MED": "M",
            "LARGE": "L",
            "XLARGE": "XL", "EXTRALARGE": "XL",
        }
        if v_str in {"XS", "S", "M", "L", "XL"}:
            return v_str
        return mapping.get(v_str, "M")


class APIEndpointSpec(BaseModel):
    id: str
    ft_id: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    description: str
    auth: dict[str, Any]
    request_body: Optional[dict[str, Any]] = None
    query_params: Optional[list[dict[str, Any]]] = None
    responses: list[dict[str, Any]]
    error_cases: list[dict[str, Any]]

    @field_validator("method", mode="before")
    @classmethod
    def coerce_method(cls, v):
        """Normalize HTTP method to uppercase."""
        normalized = str(v).upper().strip()
        if normalized in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            return normalized
        return "GET"  # safe fallback


class APIContract(BaseModel):
    version: str = "1.0.0"
    base_url: str = "http://localhost:4000"
    auth_strategy: dict[str, Any]
    cors_config: dict[str, Any]
    endpoints: list[APIEndpointSpec]
    common_error_format: dict[str, Any] = Field(default_factory=dict)
    common_success_format: dict[str, Any] = Field(default_factory=dict)


class PMOutput(BaseModel):
    tasks: list[PMTask]
    sprint_plan: list[dict[str, Any]]
    mvp_task_ids: list[str]
    deferred_task_ids: list[str]
    api_contract: APIContract
    database_choice: dict[str, Any]
    file_manifest: dict[str, Any]
    package_requirements: dict[str, Any]
    environment_variables: dict[str, Any]
    risk_flags: list[str]


class PMCriticOutput(BaseModel):
    verdict: Literal["APPROVE", "REVISE"]
    violations: list[dict[str, Any]]
    blocking_violation_count: int
    warning_violation_count: int
    quality_score: float = Field(ge=0.0, le=100.0)
    approve_threshold: int = 80
    summary_feedback: str


# ── ESTIMATION SCHEMA ─────────────────────────────────────────────────────────

class TaskEstimate(BaseModel):
    task_id: str
    task_title: str
    owner: str
    complexity: str
    hours: float
    cost_low: float
    cost_high: float
    is_critical_path: bool


class EstimationOutput(BaseModel):
    total_hours: float
    total_cost_low: float
    total_cost_high: float
    confidence: Literal["low", "medium", "high"]
    risk_buffer_pct: int
    critical_path_task_ids: list[str]
    breakdown: list[TaskEstimate]
    summary_note: str


# ── CODE GENERATION ───────────────────────────────────────────────────────────

class GeneratedFile(BaseModel):
    path: str
    content: str
    language: str


class CodeOutput(BaseModel):
    backend_files: list[GeneratedFile]
    frontend_files: list[GeneratedFile]
    setup_instructions: list[str]


# ── DOCS SCHEMA ───────────────────────────────────────────────────────────────

class DocsOutput(BaseModel):
    executive_summary: str
    statement_of_work: str
    technical_architecture: str
    effort_estimation_table: str
    risk_register: str
    technology_recommendation: str
    api_reference: str
    readme: str


# ── PIPELINE STATE ────────────────────────────────────────────────────────────

class PipelineState(BaseModel):
    # Identity
    project_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_brief: str
    started_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

    # BA
    brief_classification: Optional[BriefClassification] = None
    clarification_rounds: list[ClarificationRound] = []
    clarification_answers: list[str] = []
    ba_revision_count: int = 0
    ba_critic_feedback: Optional[str] = None
    requirements: Optional[BAOutput] = None

    # PM
    pm_revision_count: int = 0
    pm_critic_feedback: Optional[str] = None
    tasks: Optional[PMOutput] = None

    # Estimation
    estimation: Optional[EstimationOutput] = None

    # Code
    generated_code: Optional[CodeOutput] = None

    # Docs
    documentation: Optional[DocsOutput] = None

    # Pipeline control
    completed_nodes: list[str] = []
    pipeline_status: Literal[
        "running", "awaiting_clarification", "blocked", "complete", "error"
    ] = "running"
    block_reason: Optional[str] = None
    current_node: Optional[str] = None
    errors: list[dict[str, str]] = []

    # Shared project brain — grows as each node completes
    # Every agent reads this before acting so all LLMs share the same context
    project_brain: str = ""

    def mark_complete(self, node: str) -> "PipelineState":
        updated = self.model_copy()
        updated.completed_nodes = self.completed_nodes + [node]
        return updated

    def add_error(self, node: str, error: str) -> "PipelineState":
        updated = self.model_copy()
        updated.errors = self.errors + [{"node": node, "error": error}]
        return updated
