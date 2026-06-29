"""
Docs Machine — Generates 8 professional consultant deliverables.
================================================================
Pure worker: returns a dict of output fields.
Does NOT write pipeline_status / current_node / completed_nodes.

v2 changes (Previous-Work Detection):
  • Builds confirmed_tech_stack string from ACTUAL PM package_requirements,
    not from assumption. Injected into system prompt as a hard constraint
    so the LLM cannot hallucinate a different frontend framework.
  • Tech Architecture doc receives explicit "CONFIRMED TECH STACK" block
    that prevents the "Frontend built using FastAPI" class of hallucination.
  • Each document generation is independent — one failure returns a
    graceful error placeholder and does not block the others.
"""
import logging
from src.state.schema import PipelineState, DocsOutput
from src.nim.client import nim
from src.utils.agent_loader import load_agent_prompt
from src.utils.brain import inject_brain
from src.config.manifest import get_domain_profile
from src.config.settings import settings

logger = logging.getLogger(__name__)


def _resolve_tech_stack(state: PipelineState) -> str:
    """
    Derive the confirmed tech stack string from actual PM output.
    Falls back to domain profile hint if PM left packages empty.

    This is the key fix for the "Frontend built using FastAPI" hallucination:
    the docs agent is given the ACTUAL packages, not a free prompt field.
    """
    if not state.tasks:
        return "Tech stack not yet confirmed."

    t = state.tasks
    fe_pkgs: dict = t.package_requirements.get("frontend") or {}
    be_pkgs: dict = t.package_requirements.get("backend") or {}
    db = t.database_choice

    if fe_pkgs and be_pkgs:
        fe_str = ", ".join(
            f"{k} {v}" for k, v in list(fe_pkgs.items())[:5]
        )
        be_str = ", ".join(
            f"{k} {v}" for k, v in list(be_pkgs.items())[:5]
        )
        return (
            f"Frontend: {fe_str}\n"
            f"  Backend: {be_str}\n"
            f"  Database: {db.get('type', 'PostgreSQL')} {db.get('version', '')} "
            f"(ORM: {db.get('orm', 'SQLAlchemy 2.0')})\n"
            f"  Authentication: {t.api_contract.auth_strategy.get('type', 'JWT')}"
        )

    # Fallback to domain profile hint
    domain_id = (
        state.brief_classification.industry_domain
        if state.brief_classification else "generic"
    )
    return get_domain_profile(domain_id).tech_stack_hint


def _build_tech_stack_constraint(state: PipelineState) -> str:
    """
    Returns a hard constraint block injected into EVERY docs agent system prompt.
    This is the single most important previous-work detection for the docs stage:
    it reads what the PM actually decided and forbids the docs agent from inventing
    a different stack.
    """
    tech_stack = _resolve_tech_stack(state)
    return (
        "\n\n=== CONFIRMED TECH STACK — DO NOT DEVIATE ===\n"
        "The following tech stack was confirmed by the PM agent. "
        "You MUST use these exact technologies in all documentation. "
        "Do NOT reference FastAPI as a frontend framework. "
        "Do NOT invent technologies that are not listed here.\n\n"
        f"  {tech_stack}\n"
        "=== END CONFIRMED TECH STACK ==="
    )


def _build_full_context(state: PipelineState) -> str:
    """Builds the complete project data dump for document generation."""
    sections = [f"PROJECT BRAIN:\n{state.project_brain}"]

    if state.requirements:
        r = state.requirements
        sections.append("\n\nBA OUTPUT SUMMARY:")
        sections.append(f"Title: {r.project_title}")
        sections.append(f"Problem: {r.problem_statement}")
        sections.append(f"Goals: {r.business_goals}")
        sections.append(f"Roles: {r.user_roles}")
        sections.append(f"Functional Requirements ({len(r.functional_requirements)}):")
        for fr in r.functional_requirements:
            us = fr.user_story
            if isinstance(us, dict):
                story = (
                    f"As a {us.get('actor', '')}, I can {us.get('action', '')}, "
                    f"so that {us.get('benefit', '')}"
                )
            else:
                story = str(us)
            sections.append(f"  {fr.id} [{fr.priority}/{fr.complexity}]: {story}")
        sections.append(f"Risks: {r.identified_risks}")
        sections.append(f"Out of scope: {r.explicit_out_of_scope}")
        sections.append(f"Phase 2 candidates: {r.phase2_candidates}")
        sections.append(f"Open assumptions: {r.open_assumptions}")

    if state.tasks:
        t = state.tasks
        be_tasks = [task for task in t.tasks if task.owner in {"backend", "fullstack"}]
        fe_tasks = [task for task in t.tasks if task.owner == "frontend"]
        devops_tasks = [task for task in t.tasks if task.owner == "devops"]
        sections.append("\n\nPM OUTPUT SUMMARY:")
        sections.append(
            f"Total tasks: {len(t.tasks)} "
            f"(backend: {len(be_tasks)}, frontend: {len(fe_tasks)}, devops: {len(devops_tasks)})"
        )
        sections.append(f"Sprint plan: {t.sprint_plan}")
        sections.append(f"Database: {t.database_choice}")
        sections.append(f"API endpoints: {len(t.api_contract.endpoints)}")
        sections.append(f"Auth strategy: {t.api_contract.auth_strategy}")
        sections.append(f"Risk flags: {t.risk_flags}")
        sections.append(f"Package requirements: {t.package_requirements}")
        sections.append(f"Environment variables needed: {list(t.environment_variables.keys())}")

    if state.estimation:
        e = state.estimation
        sections.append("\n\nESTIMATION:")
        sections.append(
            f"Total hours: {e.total_hours:.0f}h (includes {e.risk_buffer_pct}% buffer)"
        )
        sections.append(f"Cost range: ${e.total_cost_low:,.0f}–${e.total_cost_high:,.0f}")
        sections.append(f"Confidence: {e.confidence}")
        sections.append(f"Critical path: {e.critical_path_task_ids}")
        sections.append("Breakdown by task:")
        for b in e.breakdown:
            sections.append(
                f"  {b.task_id} [{b.owner}/{b.complexity}]: {b.hours}h "
                f"${b.cost_low:,.0f}–${b.cost_high:,.0f}"
                + (" [CRITICAL]" if b.is_critical_path else "")
            )

    return "\n".join(sections)


def _generate_doc(
    doc_name: str,
    instruction: str,
    context: str,
    system_prompt: str,
) -> str:
    try:
        result = nim.complete(
            node_name="docs_agent",
            system_prompt=system_prompt,
            user_prompt=f"""
Generate the {doc_name} for this IT consultant project.

{instruction}

PROJECT DATA:
{context}

Output ONLY the document content as a formatted markdown string.
No JSON wrapper. No preamble. Start directly with the document heading.
""",
        )
        return result if isinstance(result, str) else str(result)
    except Exception as e:
        logger.error("Doc generation failed for %s: %s", doc_name, e)
        return f"## {doc_name}\n\n*Generation failed: {e}*"


def _build_api_reference_from_state(state: PipelineState) -> str:
    """Build a markdown API reference directly from PM output — no LLM call."""
    if not state.tasks:
        return "# API Reference\n\nAPI contract not available."
    c = state.tasks.api_contract
    auth = c.auth_strategy
    lines = [
        "# API Reference",
        "",
        f"**Base URL:** `{c.base_url}`  ",
        f"**Auth:** {auth.get('type', 'JWT')} "
        f"(token expiry: {auth.get('token_expiry', '15m')})",
        "",
        "| Method | Path | Description | Auth |",
        "|--------|------|-------------|------|",
    ]
    for ep in c.endpoints:
        needs_auth = "required" if ep.auth.get("required") else "public"
        lines.append(
            f"| {ep.method} | `{ep.path}` | {ep.description} | {needs_auth} |"
        )
    return "\n".join(lines)


def docs_machine_node(state: PipelineState) -> dict:
    """
    Pure worker function — returns state update dict.
    Does NOT write pipeline_status / current_node / completed_nodes.
    """
    logger.info("Docs Machine starting — project %s", state.project_id)
    updates: dict = {}

    try:
        base_prompt = load_agent_prompt("03_docs_machine.md")

        # ── Previous-work detection: inject confirmed tech stack ──────────────
        # This is the key fix: docs agent reads the ACTUAL PM output for tech stack,
        # not from a free LLM field. Prevents "Frontend built using FastAPI" class of error.
        tech_stack_constraint = _build_tech_stack_constraint(state)
        system_prompt = inject_brain(
            base_prompt + tech_stack_constraint,
            state.project_brain,
        )

        context = _build_full_context(state)
        title = state.requirements.project_title if state.requirements else "Project"

        # Build API-specific context for the API reference doc
        api_ref_context = context  # fallback
        if state.tasks:
            endpoints = state.tasks.api_contract.endpoints
            ep_lines = "\n".join(
                f"  {ep.method} {ep.path} — {ep.description} "
                f"[auth={'required' if ep.auth.get('required') else 'public'}]"
                for ep in endpoints
            )
            auth_info = state.tasks.api_contract.auth_strategy
            api_ref_context = (
                f"API Base URL: {state.tasks.api_contract.base_url}\n"
                f"Auth: {auth_info.get('type', 'JWT')} "
                f"(token_expiry={auth_info.get('token_expiry', '15m')})\n\n"
                f"Endpoints:\n{ep_lines}\n\n"
                f"Full PM JSON for reference:\n"
                f"{state.tasks.model_dump_json(indent=2)[:8000]}"
            )

        logger.info("Generating Executive Summary...")
        executive_summary = _generate_doc(
            "Executive Summary",
            "Write a 400-600 word non-technical executive summary. Business outcomes only. No jargon.",
            context, system_prompt,
        )

        logger.info("Generating Statement of Work...")
        statement_of_work = _generate_doc(
            "Statement of Work",
            "Write a formal SoW with scope, out-of-scope, deliverables, timeline, assumptions, and change management.",
            context, system_prompt,
        )

        logger.info("Generating Effort Estimation Table...")
        effort_estimation_table = _generate_doc(
            "Effort Estimation Table",
            (
                "Create a markdown table: Category | Tasks | Hours | Rate Range | Cost Low | Cost High. "
                "Group by sprint. Include totals row. Add confidence note and buffer explanation."
            ),
            context, system_prompt,
        )

        logger.info("Generating Risk Register...")
        risk_register = _generate_doc(
            "Risk Register",
            (
                "Create a markdown table: Risk | Likelihood | Impact | Mitigation | Owner. "
                "Minimum 5 risks. Risks must be specific to this project, not generic."
            ),
            context, system_prompt,
        )

        if settings.fast_demo_mode:
            # Demo mode: skip the 4 heavy LLM docs and build them from already-
            # computed state. Saves ~4-5 minutes on the throttled free tier.
            logger.info("FAST_DEMO_MODE on — building 4 remaining docs from state (no LLM)")
            tech_stack = _resolve_tech_stack(state)
            technical_architecture = (
                f"# Technical Architecture\n\n"
                f"## Confirmed Tech Stack\n\n{tech_stack}\n\n"
                f"## Overview\n\nThe system follows a standard 3-tier architecture "
                f"(client → API → database) using the confirmed stack above. "
                f"See the Statement of Work and Estimation for scope and effort detail."
            )
            technology_recommendation = (
                f"# Technology Recommendation\n\n{tech_stack}\n\n"
                f"These choices are driven directly by the confirmed requirements and "
                f"the PM execution plan. Versions are pinned in the package requirements."
            )
            api_reference = _build_api_reference_from_state(state)
            readme = (
                f"# {title}\n\n## Tech Stack\n\n{tech_stack}\n\n"
                f"## Setup\n\n1. `pip install -r requirements.txt`\n"
                f"2. Configure environment variables\n3. Run the API server\n\n"
                f"See the Statement of Work for full scope and deliverables."
            )
        else:
            logger.info("Generating Technical Architecture...")
            technical_architecture = _generate_doc(
                "Technical Architecture",
                (
                    "Describe system components, data flow, integrations, scalability approach, "
                    "and security controls. Use ONLY the confirmed tech stack listed in your "
                    "system prompt — do not reference any other frameworks."
                ),
                context, system_prompt,
            )

            logger.info("Generating Technology Recommendation...")
            technology_recommendation = _generate_doc(
                "Technology Recommendation",
                (
                    "Recommend the technology stack with specific versions from the CONFIRMED TECH STACK "
                    "in your system prompt. Justify each choice tied to project requirements. "
                    "Include alternatives considered and rejected. "
                    "Note licensing, skill requirements, and long-term maintainability."
                ),
                context, system_prompt,
            )

            logger.info("Generating API Reference...")
            api_reference = _generate_doc(
                "API Reference",
                (
                    "Create a developer-facing API reference. "
                    "For each endpoint: method, path, description, auth, request body, responses, errors. "
                    "Use markdown code blocks for schemas."
                ),
                api_ref_context, system_prompt,
            )

            logger.info("Generating README...")
            readme = _generate_doc(
                "README",
                (
                    f"Write a project README for {title}. "
                    "Include: project overview, tech stack (from CONFIRMED TECH STACK in system prompt), "
                    "local setup steps, environment variables, folder structure, and how to run locally."
                ),
                context, system_prompt,
            )

        docs = DocsOutput(
            executive_summary=executive_summary,
            statement_of_work=statement_of_work,
            technical_architecture=technical_architecture,
            effort_estimation_table=effort_estimation_table,
            risk_register=risk_register,
            technology_recommendation=technology_recommendation,
            api_reference=api_reference,
            readme=readme,
        )

        logger.info("Docs Machine complete — all 8 documents generated")

        # Return ONLY docs data — orchestrator writes lifecycle state
        updates.update({"documentation": docs})
        return updates

    except Exception as e:
        logger.exception("Docs Machine error: %s", e)
        return {
            **updates,
            "errors": state.errors + [{"node": "docs_machine", "error": str(e)}],
        }
