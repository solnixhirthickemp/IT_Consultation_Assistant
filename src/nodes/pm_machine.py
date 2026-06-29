"""
PM Machine — Project Manager Agent
====================================
Pure worker: receives state, returns a dict of output fields.
Does NOT write pipeline_status, current_node, or completed_nodes
— those are exclusively the orchestrator's responsibility (main.py).

v2 changes (Architecture Pattern 4 — Previous-Work Detection):
  • Reads PIPELINE_MANIFEST to determine if project is full-stack
  • Injects manifest-derived domain rules directly into the LLM prompt
  • Injects entity-to-CRUD instruction to prevent missing endpoints
  • Injects explicit frontend task requirement for full-stack types
  • These are CODE-LEVEL rules injected as prompt constraints,
    not LLM judgements — the validator will enforce them afterward
"""
import logging
from src.state.schema import PipelineState, PMOutput, PMCriticOutput
from src.nim.client import nim
from src.utils.agent_loader import load_agent_prompt
from src.utils.brain import inject_brain
from src.config.manifest import (
    requires_frontend,
    get_domain_profile,
    FULL_STACK_PROJECT_TYPES,
)

logger = logging.getLogger(__name__)

PM_CRITIC_RULES = """
You are a PM Output Critic for an IT consultant tool. Evaluate the technical plan.
Temperature is 0.0 — be deterministic and strict.

RULES TO CHECK:
COVERAGE:
  FR_WITHOUT_TASK          - a functional requirement from BA has no corresponding task
  ENDPOINT_MISSING_FOR_CRUD - entity mentioned in BA has no create/read/update endpoint
  AUTH_ENDPOINT_MISSING    - authentication required but no /auth/login endpoint exists
  NOTIFICATION_TASK_MISSING - BA identified notifications but no email task exists

API QUALITY:
  ENDPOINT_NO_AUTH_SPEC    - endpoint has no auth requirements defined
  RESPONSE_SCHEMA_MISSING  - endpoint has no success response schema
  PATH_NOT_RESTFUL         - path uses verbs instead of nouns (/getInvoices instead of /invoices)
  VERSION_NOT_PINNED       - package in requirements has no pinned version ("^1.0" or "*" not allowed)

PLANNING QUALITY:
  SPRINT_OVERLOADED        - sprint has >80 hours of tasks (unrealistic for 2-week sprint)
  XL_TASK_NOT_SPLIT        - XL complexity task with no breakdown into subtasks
  CRITICAL_DEPENDENCY_MISSING - task depends on another task that does not exist in the plan
  NO_DEVOPS_TASK           - no infrastructure/deployment tasks in plan

Score >= 80 AND no blocking violations → APPROVE. Otherwise → REVISE.

Respond ONLY with JSON:
{
  "verdict": "APPROVE" or "REVISE",
  "violations": [
    {
      "rule": "RULE_CODE",
      "location": "task ID or endpoint path",
      "evidence": "exact detail",
      "suggestion": "specific fix",
      "blocking": true or false
    }
  ],
  "blocking_violation_count": integer,
  "warning_violation_count": integer,
  "quality_score": 0-100,
  "approve_threshold": 80,
  "summary_feedback": "one paragraph of actionable feedback"
}
"""


def _build_manifest_constraints(state: PipelineState) -> str:
    """
    Build a CONTRACT CONSTRAINTS block derived from the pipeline manifest.
    This is injected directly into the PM agent's user prompt as hard rules
    that the LLM must follow — not suggestions. The validator enforces them
    afterward in code.

    This is the "previous-work detection" step: we read what the BA produced
    (project type, entities, user roles) and derive explicit constraints for
    the PM from that context.
    """
    if not state.requirements:
        return ""

    r = state.requirements
    lines: list[str] = [
        "=== CONTRACT CONSTRAINTS (you MUST satisfy these — they will be validated) ===",
    ]

    # ── Constraint 1: Full-stack frontend requirement ─────────────────────────
    project_type = r.project_type or "crud_web_app"
    if requires_frontend(project_type):
        lines.append(
            "\n[RULE PM-001 — MANDATORY] This is a FULL-STACK application "
            f"(project_type='{project_type}').\n"
            "You MUST generate tasks with owner='frontend' for:\n"
            "  • Login page and authentication UI\n"
            "  • Each major data view (inventory list, invoice form, reports dashboard)\n"
            "  • Any user-facing form or table\n"
            "Failure to include frontend tasks is a contract violation that blocks the pipeline."
        )
        lines.append(
            "\n[RULE PM-002 — MANDATORY] package_requirements.frontend MUST NOT be empty.\n"
            "Include at minimum: react, react-dom, typescript, vite, axios, react-router-dom"
        )
    else:
        lines.append(
            f"\n[INFO] Project type '{project_type}' is backend/API only. "
            "No frontend tasks required."
        )

    # ── Constraint 2: CRUD completeness per entity ────────────────────────────
    entity_names = [e.name for e in r.data_entities]
    if entity_names:
        lines.append(
            f"\n[RULE PM-005 — EXPECTED] The BA defined these data entities: "
            f"{entity_names}.\n"
            "For each entity, ensure at least these endpoints exist:\n"
            + "\n".join(
                f"  • POST /api/v1/{e.lower().replace(' ', '-')}s  (Create)\n"
                f"  • GET  /api/v1/{e.lower().replace(' ', '-')}s  (List)\n"
                f"  • PUT  /api/v1/{e.lower().replace(' ', '-')}s/{{id}}  (Update)"
                for e in entity_names
            )
        )

    # ── Constraint 3: Auth endpoints ──────────────────────────────────────────
    lines.append(
        "\n[RULE PM-004 — MANDATORY] Auth endpoints required:\n"
        "  • POST /api/v1/auth/login    (returns JWT)\n"
        "  • POST /api/v1/auth/refresh  (refreshes expired token)\n"
        "  • POST /api/v1/auth/logout   (revokes token)"
    )

    # ── Constraint 4: Domain-specific tech stack ──────────────────────────────
    domain_profile = get_domain_profile(
        state.brief_classification.industry_domain
        if state.brief_classification else "generic"
    )
    lines.append(
        f"\n[DOMAIN HINT — {domain_profile.display_name.upper()}] "
        f"Recommended tech stack:\n  {domain_profile.tech_stack_hint}"
    )

    # ── Constraint 5: Dependency integrity ───────────────────────────────────
    lines.append(
        "\n[RULE PM-003 — MANDATORY] All task.dependencies values must reference "
        "task IDs that exist in your tasks list. No dangling dependencies."
    )

    lines.append("=== END CONTRACT CONSTRAINTS ===")
    return "\n".join(lines)


def _generate_pm_output(state: PipelineState, critic_feedback: str | None = None) -> PMOutput:
    base_prompt = load_agent_prompt("02_project_manager.md")
    system_prompt = inject_brain(base_prompt, state.project_brain)

    ba_json = state.requirements.model_dump_json(indent=2) if state.requirements else "{}"
    fr_count = len(state.requirements.functional_requirements) if state.requirements else 0

    feedback_section = ""
    if critic_feedback:
        feedback_section = (
            f"\n\n--- CRITIC FEEDBACK (fix these issues before responding) ---\n"
            f"{critic_feedback}"
        )

    # Build manifest-derived constraints block (previous-work detection)
    constraints = _build_manifest_constraints(state)

    user_prompt = f"""
Generate a complete technical project plan. Output ONLY valid JSON. No preamble.

{constraints}

BA Requirements Document:
{ba_json}
{feedback_section}

EXACT JSON structure required:
{{
  "tasks": [
    {{
      "id": "TASK-001",
      "ft_id": "FT-001",
      "title": "string",
      "description": "string",
      "owner": "backend or frontend or devops or fullstack",
      "priority": "P0 or P1 or P2",
      "complexity": "XS or S or M or L or XL",
      "acceptance_criteria": ["string"],
      "dependencies": ["TASK-002"],
      "technical_guidance": {{"approach": "string", "key_decisions": ["string"], "avoid": ["string"]}}
    }}
  ],
  "sprint_plan": [
    {{
      "sprint": 1,
      "name": "string",
      "task_ids": ["TASK-001"],
      "estimated_hours": 40,
      "goal": "string"
    }}
  ],
  "mvp_task_ids": ["TASK-001"],
  "deferred_task_ids": ["TASK-015"],
  "api_contract": {{
    "version": "1.0.0",
    "base_url": "http://localhost:4000/api/v1",
    "auth_strategy": {{"type": "JWT", "token_expiry": "15m", "refresh_expiry": "7d"}},
    "cors_config": {{"allowed_origins": ["http://localhost:3000"], "allowed_methods": ["GET","POST","PUT","PATCH","DELETE"], "allow_credentials": true}},
    "endpoints": [
      {{
        "id": "EP-001",
        "ft_id": "FT-001",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "description": "string",
        "auth": {{"required": false}},
        "request_body": {{"email": "string", "password": "string"}},
        "query_params": null,
        "responses": [{{"status": 200, "schema": {{"token": "string", "user": {{}}}}}}],
        "error_cases": [{{"status": 401, "reason": "invalid credentials"}}]
      }}
    ],
    "common_error_format": {{"error": "string", "code": "string", "details": {{}}}},
    "common_success_format": {{"data": {{}}, "message": "string"}}
  }},
  "database_choice": {{"type": "PostgreSQL", "version": "16", "orm": "SQLAlchemy 2.0", "reason": "string"}},
  "file_manifest": {{"backend": ["app/main.py", "app/models/"], "frontend": ["src/App.tsx", "src/pages/", "src/components/"]}},
  "package_requirements": {{"backend": {{"fastapi": "0.115.0", "sqlalchemy": "2.0.36", "alembic": "1.13.0", "python-jose": "3.3.0", "passlib": "1.7.4"}}, "frontend": {{"react": "18.3.0", "react-dom": "18.3.0", "typescript": "5.6.0", "vite": "6.0.0", "axios": "1.7.0", "react-router-dom": "6.28.0", "recharts": "2.13.0"}}}},
  "environment_variables": {{"DATABASE_URL": "string", "JWT_SECRET": "string", "VITE_API_URL": "string"}},
  "risk_flags": ["string"]
}}

Generate tasks for ALL {fr_count} functional requirements.
Remember: this is a full-stack application — include BOTH backend API tasks AND frontend UI tasks.
Keep descriptions to one short sentence each so the JSON stays compact and complete.
"""
    return nim.complete(
        node_name="pm_agent",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=PMOutput,
    )


def _run_pm_critic(pm_output: PMOutput, state: PipelineState) -> PMCriticOutput:
    fr_ids = (
        [fr.id for fr in state.requirements.functional_requirements]
        if state.requirements else []
    )
    task_ft_ids = [t.ft_id for t in pm_output.tasks]
    uncovered = [fid for fid in fr_ids if fid not in task_ft_ids]

    system_prompt = inject_brain(PM_CRITIC_RULES, state.project_brain)

    return nim.complete(
        node_name="pm_critic",
        system_prompt=system_prompt,
        user_prompt=f"""
BA Functional Requirement IDs: {fr_ids}
FR IDs with NO task coverage: {uncovered}

PM Output to Review:
{pm_output.model_dump_json(indent=2)}
""",
        response_schema=PMCriticOutput,
    )


def pm_machine_node(state: PipelineState) -> dict:
    """
    Pure worker function — returns state update dict.
    Does NOT write pipeline_status / current_node / completed_nodes.
    The orchestrator (main.py) is the sole writer of lifecycle state.
    """
    logger.info("PM Machine starting — project %s", state.project_id)
    updates: dict = {}

    try:
        revision_count = state.pm_revision_count
        critic_feedback = state.pm_critic_feedback
        pm_output = None

        from src.config.settings import settings
        while revision_count <= settings.max_pm_critic_revisions:
            pm_output = _generate_pm_output(state, critic_feedback)
            logger.info(
                "PM output generated: %d tasks (%d frontend), %d endpoints",
                len(pm_output.tasks),
                sum(1 for t in pm_output.tasks if t.owner == "frontend"),
                len(pm_output.api_contract.endpoints),
            )

            critic_result = _run_pm_critic(pm_output, state)
            logger.info(
                "PM Critic revision %d: verdict=%s score=%s",
                revision_count, critic_result.verdict, critic_result.quality_score,
            )

            if critic_result.verdict == "APPROVE":
                break

            revision_count += 1
            violation_details = "\n".join(
                f"- [{v.get('rule')}] {v.get('location')}: {v.get('evidence')} → FIX: {v.get('suggestion')}"
                for v in critic_result.violations
                if v.get("blocking")
            )
            critic_feedback = (
                f"BLOCKING VIOLATIONS TO FIX:\n{violation_details}\n\n"
                f"SUMMARY: {critic_result.summary_feedback}"
            )

            if revision_count > settings.max_pm_critic_revisions:
                logger.warning("PM max revisions reached — using best available output")
                break

        # Return ONLY the PM's data — no lifecycle state writes
        updates.update({
            "tasks": pm_output,
            "pm_revision_count": revision_count,
            "pm_critic_feedback": critic_feedback,
        })
        return updates

    except Exception as e:
        logger.exception("PM Machine error: %s", e)
        return {
            **updates,
            "errors": state.errors + [{"node": "pm_machine", "error": str(e)}],
        }
