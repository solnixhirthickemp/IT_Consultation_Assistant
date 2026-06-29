"""
Typed BrainContext
==================
Replaces the raw string assembly in brain.py.

Root cause fixed (Bug #2):
  The old brain.py indexed answers by round number (i), so all questions
  in round 1 showed clarification_answers[0]. This file uses a global
  question index that advances across ALL questions in ALL rounds.

Design:
  • build_brain_context(state) → BrainContext  (validated, typed object)
  • BrainContext.to_prompt_string()             (serialises to LLM-ready string)
  • inject_brain_context(prompt, ctx)           (prepend to any system prompt)

Agents receive a string (backward-compatible), but the string is now built
from a validated structured object instead of ad-hoc string concatenation.
"""
from __future__ import annotations

import logging
from typing import Optional, TYPE_CHECKING

from pydantic import BaseModel, Field

from src.config.manifest import BRAIN_SECTION_HEADERS, get_domain_profile

if TYPE_CHECKING:
    from src.state.schema import PipelineState

logger = logging.getLogger(__name__)


# ── Typed Models ──────────────────────────────────────────────────────────────

class QAPair(BaseModel):
    """One question and its corresponding client answer."""
    round_number: int
    question_index: int          # Global index across all rounds (0-based)
    dimension: str               # e.g. "primary_users", "auth_requirements"
    question: str
    answer: Optional[str] = None  # None if client has not yet answered


class BrainContext(BaseModel):
    """
    Structured, validated context object passed to all agents.
    Call to_prompt_string() to serialise for LLM injection.
    """
    project_id: str
    project_type: Optional[str] = None
    industry_domain: Optional[str] = None
    brief_completeness: Optional[str] = None
    confidence: Optional[str] = None

    # Correctly indexed Q&A pairs (fixed bug #2)
    qa_pairs: list[QAPair] = Field(default_factory=list)

    # BA output summary
    problem_statement: Optional[str] = None
    business_goals: list[str] = Field(default_factory=list)
    user_roles: list[str] = Field(default_factory=list)
    functional_requirement_count: int = 0
    estimated_complexity: Optional[str] = None
    mvp_scope: list[str] = Field(default_factory=list)
    key_risks: list[str] = Field(default_factory=list)
    technical_constraints: list[str] = Field(default_factory=list)

    # PM output summary (set after PM stage)
    confirmed_tech_stack: Optional[str] = None   # From manifest domain profile or PM packages
    auth_type: Optional[str] = None
    database_type: Optional[str] = None
    api_version: Optional[str] = None
    task_count: int = 0
    sprint_count: int = 0
    endpoint_count: int = 0
    pm_risk_flags: list[str] = Field(default_factory=list)
    frontend_packages: dict[str, str] = Field(default_factory=dict)
    backend_packages: dict[str, str] = Field(default_factory=dict)

    # Estimation summary (set after estimation stage)
    total_hours: Optional[float] = None
    cost_low: Optional[float] = None
    cost_high: Optional[float] = None
    estimation_confidence: Optional[str] = None
    risk_buffer_pct: Optional[int] = None
    critical_path: list[str] = Field(default_factory=list)

    # Validation meta
    unanswered_questions: list[str] = Field(default_factory=list)
    has_all_answers: bool = True

    def to_prompt_string(self) -> str:
        """
        Serialise to LLM-ready string.
        This is the ONLY method that produces the string injected into prompts.
        All agents call this — never build the string themselves.
        """
        H = BRAIN_SECTION_HEADERS
        parts: list[str] = [H["header"]]

        # Classification
        if self.project_type:
            parts.append(
                f"\n{H['classification']}\n"
                f"  TYPE: {self.project_type.replace('_', ' ').title()} | "
                f"DOMAIN: {(self.industry_domain or 'generic').title()} | "
                f"CONFIDENCE: {(self.confidence or 'medium').upper()}"
            )

        # Correctly mapped Q&A history
        if self.qa_pairs:
            parts.append(f"\n{H['qa_history']}")
            for pair in self.qa_pairs:
                answer_str = (
                    f"\n    CLIENT ANSWERED [{pair.dimension}]: {pair.answer}"
                    if pair.answer else
                    f"\n    ⚠ NOT YET ANSWERED [{pair.dimension}]"
                )
                parts.append(
                    f"  Q{pair.question_index + 1} (Round {pair.round_number}): "
                    f"{pair.question}{answer_str}"
                )

        # Business context (from BA)
        if self.problem_statement:
            parts.append(f"\n{H['business']}")
            parts.append(f"  PROBLEM: {self.problem_statement}")
            if self.business_goals:
                parts.append(f"  GOALS: {'; '.join(self.business_goals)}")
            if self.user_roles:
                parts.append(f"  USER ROLES: {', '.join(self.user_roles)}")
            if self.functional_requirement_count:
                parts.append(
                    f"  REQUIREMENTS: {self.functional_requirement_count} FRs | "
                    f"complexity={self.estimated_complexity}"
                )
            if self.mvp_scope:
                parts.append(f"  MVP SCOPE: {', '.join(self.mvp_scope)}")
            if self.key_risks:
                parts.append(f"  KEY RISKS: {'; '.join(self.key_risks[:3])}")
            if self.technical_constraints:
                parts.append(f"  CONSTRAINTS: {'; '.join(self.technical_constraints[:3])}")

        # Technical decisions (from PM)
        if self.auth_type or self.database_type:
            parts.append(f"\n{H['technical']}")
            parts.append(
                f"  auth={self.auth_type or 'JWT'} | "
                f"database={self.database_type or 'PostgreSQL'} | "
                f"api_version={self.api_version or '1.0.0'}"
            )
            if self.task_count:
                parts.append(
                    f"  TASK PLAN: {self.task_count} tasks across "
                    f"{self.sprint_count} sprints"
                )
            if self.endpoint_count:
                parts.append(f"  API CONTRACT: {self.endpoint_count} endpoints")
            if self.pm_risk_flags:
                parts.append(f"  PM RISK FLAGS: {'; '.join(self.pm_risk_flags[:3])}")

        # Confirmed tech stack (critical — prevents hallucination in Docs agent)
        if self.confirmed_tech_stack:
            parts.append(f"\n{H['tech_stack']}\n  {self.confirmed_tech_stack}")
            if self.frontend_packages:
                pkg_str = ", ".join(
                    f"{k}@{v}" for k, v in list(self.frontend_packages.items())[:6]
                )
                parts.append(f"  FRONTEND PACKAGES: {pkg_str}")
            if self.backend_packages:
                pkg_str = ", ".join(
                    f"{k}@{v}" for k, v in list(self.backend_packages.items())[:6]
                )
                parts.append(f"  BACKEND PACKAGES: {pkg_str}")

        # Estimation
        if self.total_hours is not None:
            parts.append(f"\n{H['estimation']}")
            parts.append(
                f"  {self.total_hours:.0f} hours | "
                f"${self.cost_low:,.0f}–${self.cost_high:,.0f} | "
                f"confidence={self.estimation_confidence} | "
                f"buffer={self.risk_buffer_pct}%"
            )
            if self.critical_path:
                parts.append(f"  CRITICAL PATH: {', '.join(self.critical_path[:5])}")

        parts.append(f"\n{H['footer']}")
        return "\n".join(parts)


# ── Builder ───────────────────────────────────────────────────────────────────

def build_brain_context(state: "PipelineState") -> BrainContext:
    """
    Build a validated BrainContext from the current pipeline state.

    Key fix: uses a GLOBAL question index (q_idx) that increments for every
    question across ALL rounds. This correctly maps answers to questions
    instead of mapping the same round answer to every question in that round.
    """
    ctx = BrainContext(project_id=state.project_id)

    # ── Classification ────────────────────────────────────────────────────────
    if state.brief_classification:
        c = state.brief_classification
        ctx = ctx.model_copy(update={
            "project_type": c.project_type,
            "industry_domain": c.industry_domain,
            "brief_completeness": c.brief_completeness,
            "confidence": c.confidence,
        })

    # ── Q&A History (THE FIX) ─────────────────────────────────────────────────
    qa_pairs: list[QAPair] = []
    q_idx = 0  # Global question counter — advances for every question in every round

    for rnd in state.clarification_rounds:
        for question in rnd.questions:
            # Each question gets its own answer from the flat answers list
            answer = (
                state.clarification_answers[q_idx]
                if q_idx < len(state.clarification_answers)
                else None
            )
            qa_pairs.append(QAPair(
                round_number=rnd.round_number,
                question_index=q_idx,
                dimension=question.dimension,
                question=question.question,
                answer=answer,
            ))
            q_idx += 1

    unanswered = [p.dimension for p in qa_pairs if p.answer is None]
    ctx = ctx.model_copy(update={
        "qa_pairs": qa_pairs,
        "unanswered_questions": unanswered,
        "has_all_answers": len(unanswered) == 0,
    })

    if unanswered:
        logger.warning(
            "BrainContext built with %d unanswered questions for project %s: %s",
            len(unanswered), state.project_id, unanswered
        )

    # ── BA Output ─────────────────────────────────────────────────────────────
    if state.requirements:
        r = state.requirements
        goals = [
            f"{g.get('goal', '')} [metric: {g.get('metric', 'TBD')}]"
            for g in r.business_goals
        ]
        roles = [
            f"{u.get('name', '')} ({u.get('type', '')})"
            for u in r.user_roles
        ]
        risks = [item.get("risk", "") for item in r.identified_risks[:3]]
        ctx = ctx.model_copy(update={
            "problem_statement": r.problem_statement,
            "business_goals": goals,
            "user_roles": roles,
            "functional_requirement_count": len(r.functional_requirements),
            "estimated_complexity": r.estimated_complexity,
            "mvp_scope": r.recommended_mvp_scope,
            "key_risks": risks,
            "technical_constraints": r.technical_constraints[:3],
        })

    # ── PM Output ─────────────────────────────────────────────────────────────
    if state.tasks:
        t = state.tasks
        auth = t.api_contract.auth_strategy
        db = t.database_choice

        # Build confirmed tech stack from actual PM output + domain profile
        domain_profile = get_domain_profile(
            state.brief_classification.industry_domain
            if state.brief_classification else "generic"
        )
        fe_pkgs: dict[str, str] = t.package_requirements.get("frontend", {}) or {}
        be_pkgs: dict[str, str] = t.package_requirements.get("backend", {}) or {}

        # If PM left frontend empty, use domain profile hint for display only
        tech_stack_str = domain_profile.tech_stack_hint
        if fe_pkgs:
            fe_str = " + ".join(f"{k} {v}" for k, v in list(fe_pkgs.items())[:3])
            be_str = " + ".join(f"{k} {v}" for k, v in list(be_pkgs.items())[:3])
            tech_stack_str = (
                f"Frontend: {fe_str} | "
                f"Backend: {be_str} | "
                f"DB: {db.get('type', 'PostgreSQL')} {db.get('version', '')}"
            )

        ctx = ctx.model_copy(update={
            "auth_type": auth.get("type", "JWT"),
            "database_type": db.get("type", "PostgreSQL"),
            "api_version": t.api_contract.version,
            "task_count": len(t.tasks),
            "sprint_count": len(t.sprint_plan),
            "endpoint_count": len(t.api_contract.endpoints),
            "pm_risk_flags": t.risk_flags[:3],
            "frontend_packages": fe_pkgs,
            "backend_packages": be_pkgs,
            "confirmed_tech_stack": tech_stack_str,
        })

    # ── Estimation ────────────────────────────────────────────────────────────
    if state.estimation:
        e = state.estimation
        ctx = ctx.model_copy(update={
            "total_hours": e.total_hours,
            "cost_low": e.total_cost_low,
            "cost_high": e.total_cost_high,
            "estimation_confidence": e.confidence,
            "risk_buffer_pct": e.risk_buffer_pct,
            "critical_path": e.critical_path_task_ids[:5],
        })

    return ctx


def inject_brain_context(system_prompt: str, ctx: "BrainContext | str") -> str:
    """
    Prepend brain context to any system prompt.
    Accepts either a BrainContext object or an already-serialised string
    (for backward compatibility with callers that still pass project_brain str).
    """
    if not ctx:
        return system_prompt
    brain_str = ctx.to_prompt_string() if isinstance(ctx, BrainContext) else ctx
    if not brain_str:
        return system_prompt
    return f"{brain_str}\n\n{system_prompt}"
