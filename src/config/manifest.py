"""
PIPELINE MANIFEST v2.0
======================
Single Source of Truth for the entire IT Consultant AI pipeline.

Every agent, validator, and the orchestrator imports from this file.
No agent may assume a rule that is not declared here.
No agent may produce output that violates a contract declared here.

Design principle: Build the verification layer first. Agents slot into it.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# ── Pipeline Identity ─────────────────────────────────────────────────────────

PIPELINE_ID = "it_consultant_v2"
PIPELINE_VERSION = "2.0.0"


# ── Stage Definitions (canonical order) ──────────────────────────────────────

@dataclass(frozen=True)
class StageDefinition:
    stage_id: str
    display_name: str
    description: str
    produces_key: str          # Key in PipelineState that this stage populates
    max_steps: int             # Number of SSE steps to declare
    is_skippable: bool = True  # Can be skipped if produces_key already in state


PIPELINE_STAGES: list[StageDefinition] = [
    StageDefinition(
        stage_id="ba_machine",
        display_name="Business Analyst",
        description="Transforms client brief into complete, PM-ready requirements document",
        produces_key="requirements",
        max_steps=4,
    ),
    StageDefinition(
        stage_id="pm_machine",
        display_name="Project Manager",
        description="Translates requirements into technical execution plan with tasks and API contract",
        produces_key="tasks",
        max_steps=3,
    ),
    StageDefinition(
        stage_id="estimation",
        display_name="Estimation Engine",
        description="Rules-based effort and cost estimation — deterministic, no LLM",
        produces_key="estimation",
        max_steps=1,
    ),
    StageDefinition(
        stage_id="docs_machine",
        display_name="Docs Machine",
        description="Generates 8 professional consultant deliverables from all prior outputs",
        produces_key="documentation",
        max_steps=8,
    ),
]

# Ordered stage IDs for orchestrator sequencing
STAGE_SEQUENCE: list[str] = [s.stage_id for s in PIPELINE_STAGES]

# Lookup by stage_id
STAGE_BY_ID: dict[str, StageDefinition] = {s.stage_id: s for s in PIPELINE_STAGES}


# ── Project Type Classification ───────────────────────────────────────────────

# Project types that require BOTH a backend AND a frontend component.
# PM agent MUST generate tasks with owner="frontend" for these types.
FULL_STACK_PROJECT_TYPES: frozenset[str] = frozenset({
    "crud_web_app",
    "ecommerce",
    "social_platform",
    "document_system",
    "realtime_system",
})

# Project types that are backend/API only — no frontend tasks required.
BACKEND_ONLY_PROJECT_TYPES: frozenset[str] = frozenset({
    "api_service",
    "data_pipeline",
    "ml_application",
})


def requires_frontend(project_type: str) -> bool:
    """Return True if this project type requires frontend tasks in the PM output."""
    return project_type in FULL_STACK_PROJECT_TYPES


# ── Domain Profiles ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DomainProfile:
    domain_id: str
    display_name: str
    # Entities that SHOULD exist for this domain (used by BA validator as warnings)
    expected_entities: list[str]
    # Per-entity fields that are domain-specific and commonly missing
    domain_specific_fields: dict[str, list[str]]
    # Recommended tech stack hint injected into PM and Docs agents
    tech_stack_hint: str
    # Common out-of-scope items for this domain (used in BA prompt)
    typical_out_of_scope: list[str]


DOMAIN_PROFILES: dict[str, DomainProfile] = {
    "retail": DomainProfile(
        domain_id="retail",
        display_name="Retail / Jewellery / Shop",
        expected_entities=["Product", "Invoice", "Customer", "User"],
        domain_specific_fields={
            "inventory": ["sku", "category", "quantity", "status", "price"],
            "invoice": ["line_items", "total", "status", "customer_ref"],
            "product": ["sku", "category", "price", "quantity", "status"],
        },
        tech_stack_hint=(
            "React 18 + TypeScript (frontend) | "
            "FastAPI 0.115 + SQLAlchemy 2.0 (backend) | "
            "PostgreSQL 16 (database) | "
            "JWT authentication"
        ),
        typical_out_of_scope=[
            "Integration with external accounting systems",
            "Native mobile application",
            "Real-time inventory sync with suppliers",
        ],
    ),
    "finance": DomainProfile(
        domain_id="finance",
        display_name="Finance / Banking",
        expected_entities=["Account", "Transaction", "User", "Report"],
        domain_specific_fields={
            "transaction": ["amount", "currency", "status", "reference_id", "timestamp"],
            "account": ["account_number", "balance", "type", "status"],
        },
        tech_stack_hint=(
            "React 18 + TypeScript (frontend) | "
            "FastAPI + SQLAlchemy (backend) | "
            "PostgreSQL (database) | "
            "JWT + MFA authentication"
        ),
        typical_out_of_scope=["Trading algorithms", "Regulatory reporting"],
    ),
    "healthcare": DomainProfile(
        domain_id="healthcare",
        display_name="Healthcare",
        expected_entities=["Patient", "Appointment", "Doctor", "Record"],
        domain_specific_fields={
            "patient": ["dob", "gender", "medical_record_number", "insurance_id"],
            "appointment": ["scheduled_at", "status", "type", "provider_id"],
        },
        tech_stack_hint=(
            "React 18 + TypeScript (frontend) | "
            "FastAPI + SQLAlchemy (backend) | "
            "PostgreSQL (database) | "
            "OAuth2 + RBAC"
        ),
        typical_out_of_scope=["HIPAA compliance automation", "Medical device integration"],
    ),
    "logistics": DomainProfile(
        domain_id="logistics",
        display_name="Logistics / Supply Chain",
        expected_entities=["Shipment", "Order", "Warehouse", "Driver"],
        domain_specific_fields={
            "shipment": ["tracking_number", "status", "origin", "destination", "eta"],
            "order": ["order_number", "status", "items", "weight"],
        },
        tech_stack_hint=(
            "React 18 + TypeScript (frontend) | "
            "FastAPI + SQLAlchemy (backend) | "
            "PostgreSQL + PostGIS (database) | "
            "JWT authentication"
        ),
        typical_out_of_scope=["Real-time GPS tracking hardware", "Customs clearance"],
    ),
    "generic": DomainProfile(
        domain_id="generic",
        display_name="Generic",
        expected_entities=["User", "Record"],
        domain_specific_fields={},
        tech_stack_hint=(
            "React 18 + TypeScript (frontend) | "
            "FastAPI + SQLAlchemy (backend) | "
            "PostgreSQL (database) | "
            "JWT authentication"
        ),
        typical_out_of_scope=[],
    ),
}

# Fallback for unmapped domains
_DEFAULT_DOMAIN = DOMAIN_PROFILES["generic"]


def get_domain_profile(domain_id: str) -> DomainProfile:
    """Return the domain profile for this industry domain, or the generic fallback."""
    return DOMAIN_PROFILES.get(domain_id, _DEFAULT_DOMAIN)


# ── BA Contract Rules (authoritative list) ────────────────────────────────────

@dataclass(frozen=True)
class ContractRule:
    rule_id: str
    description: str
    is_blocking: bool   # True = pipeline cannot proceed if this fails
    auto_fixable: bool  # True = validator can attempt an automatic repair


BA_CONTRACT_RULES: list[ContractRule] = [
    ContractRule(
        rule_id="BA-001",
        description="All entity names in FT.data_entities_affected must exist in data_entities",
        is_blocking=True,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="BA-002",
        description="FT.notification_triggered=True must have non-empty notification_recipients",
        is_blocking=False,
        auto_fixable=True,   # Auto-fix: add first user_role as recipient
    ),
    ContractRule(
        rule_id="BA-003",
        description="Minimum 5 functional requirements",
        is_blocking=True,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="BA-004",
        description="Minimum 3 data entities",
        is_blocking=True,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="BA-005",
        description="Each data entity must have at least 3 core fields",
        is_blocking=False,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="BA-006",
        description="Each FT must have at least 2 acceptance criteria",
        is_blocking=False,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="BA-007",
        description="Every stated client requirement (from clarification answers) must appear "
                    "in scope, phase2_candidates, or explicit_out_of_scope",
        is_blocking=False,
        auto_fixable=True,   # Auto-fix: add to phase2_candidates if not found
    ),
]


# ── PM Contract Rules ─────────────────────────────────────────────────────────

PM_CONTRACT_RULES: list[ContractRule] = [
    ContractRule(
        rule_id="PM-001",
        description="Full-stack project types must have at least one task with owner='frontend'",
        is_blocking=True,
        auto_fixable=True,   # Auto-fix: inject scaffold frontend tasks
    ),
    ContractRule(
        rule_id="PM-002",
        description="Full-stack projects must have non-empty package_requirements.frontend",
        is_blocking=False,
        auto_fixable=True,   # Auto-fix: inject default React packages
    ),
    ContractRule(
        rule_id="PM-003",
        description="All task.dependencies must reference task IDs that exist in the task list",
        is_blocking=True,
        auto_fixable=True,   # Auto-fix: remove dangling dependency references
    ),
    ContractRule(
        rule_id="PM-004",
        description="An auth login endpoint (POST .../auth/login) must exist",
        is_blocking=False,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="PM-005",
        description="Each entity in BA output must have at least one POST endpoint",
        is_blocking=False,
        auto_fixable=False,
    ),
    ContractRule(
        rule_id="PM-006",
        description="sprint_plan must reference at least one task",
        is_blocking=True,
        auto_fixable=False,
    ),
]


# ── Default Frontend Packages (injected by PM auto-fix) ──────────────────────

DEFAULT_FRONTEND_PACKAGES: dict[str, str] = {
    "react": "18.3.0",
    "react-dom": "18.3.0",
    "typescript": "5.6.0",
    "vite": "6.0.0",
    "axios": "1.7.0",
    "react-router-dom": "6.28.0",
    "recharts": "2.13.0",      # Charts for business analysis dashboards
    "@tanstack/react-query": "5.62.0",
}

# Scaffold frontend tasks injected when PM-001 auto-fix triggers
SCAFFOLD_FRONTEND_TASKS: list[dict] = [
    {
        "id": "TASK-FE-001",
        "ft_id": "FT-001",
        "title": "Build login page and authentication UI",
        "description": "React login form with JWT token storage, error states, and role-based redirect after login",
        "owner": "frontend",
        "priority": "P0",
        "complexity": "S",
        "acceptance_criteria": [
            "Login form submits to /api/v1/auth/login",
            "JWT token stored in httpOnly cookie or localStorage",
            "Owner redirected to full dashboard; staff to inventory view",
        ],
        "dependencies": ["TASK-001"],
        "technical_guidance": {
            "approach": "React 18 + React Router 6 + Axios for API calls",
            "key_decisions": ["Use React Context for auth state", "Protected routes via HOC"],
            "avoid": ["Storing raw password in state", "Plain localStorage without expiry"],
        },
    },
    {
        "id": "TASK-FE-002",
        "ft_id": "FT-002",
        "title": "Build inventory management UI",
        "description": "Searchable, sortable inventory list with inline quantity edit and add/edit/delete modals",
        "owner": "frontend",
        "priority": "P1",
        "complexity": "M",
        "acceptance_criteria": [
            "Inventory table loads from GET /api/v1/inventory",
            "Staff can edit quantity; owner can add/delete items",
            "Search filters by name, category, SKU",
        ],
        "dependencies": ["TASK-FE-001"],
        "technical_guidance": {
            "approach": "React Table or plain table with useState pagination",
            "key_decisions": ["Optimistic UI updates on stock change"],
            "avoid": ["Fetching entire inventory on every keystroke"],
        },
    },
    {
        "id": "TASK-FE-003",
        "ft_id": "FT-003",
        "title": "Build invoice generation form UI",
        "description": "Multi-step invoice form: select customer → add line items from inventory → review total → submit",
        "owner": "frontend",
        "priority": "P1",
        "complexity": "L",
        "acceptance_criteria": [
            "Line items pull from inventory dropdown",
            "Total auto-computed from line items",
            "Generated invoice shown as printable PDF preview",
        ],
        "dependencies": ["TASK-FE-002"],
        "technical_guidance": {
            "approach": "Multi-step form with React state, react-to-print for PDF",
            "key_decisions": ["Auto-compute subtotals client-side before submit"],
            "avoid": ["Letting user manually enter total — always compute from items"],
        },
    },
    {
        "id": "TASK-FE-004",
        "ft_id": "FT-004",
        "title": "Build business analytics dashboard",
        "description": "Owner dashboard with revenue charts (monthly), inventory turnover, top-selling items using Recharts",
        "owner": "frontend",
        "priority": "P2",
        "complexity": "XL",
        "acceptance_criteria": [
            "Revenue line chart from GET /api/v1/reports",
            "Inventory status bar chart",
            "Export to CSV button for reports",
        ],
        "dependencies": ["TASK-FE-001"],
        "technical_guidance": {
            "approach": "Recharts for data visualisation, react-query for data fetching",
            "key_decisions": ["Aggregate on backend, not frontend"],
            "avoid": ["Loading raw invoice list and aggregating in browser"],
        },
    },
]


# ── Checkpoint Configuration ──────────────────────────────────────────────────

CHECKPOINT_DIR_NAME = "it_solution_builder_checkpoints"


# ── Brain Context Configuration ───────────────────────────────────────────────

# Section headers used in the brain prompt string (kept consistent for all agents)
BRAIN_SECTION_HEADERS = {
    "header":       "=== PROJECT BRAIN v2 (established facts — all agents must trust these) ===",
    "qa_history":   "CLIENT Q&A HISTORY (indexed by question, not round):",
    "classification": "PROJECT CLASSIFICATION:",
    "business":     "BUSINESS CONTEXT:",
    "technical":    "TECHNICAL DECISIONS (from PM):",
    "estimation":   "ESTIMATION:",
    "tech_stack":   "CONFIRMED TECH STACK (use exactly — do not invent alternatives):",
    "footer":       "=== END PROJECT BRAIN ===",
}
