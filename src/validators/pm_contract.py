"""
PM Contract Validator
=====================
Pure Python — no LLM calls. Runs after PM output generation.

Every rule here corresponds to a ContractRule declared in manifest.py.
Critical auto-fix: if the project is full-stack but the PM generated
zero frontend tasks, this validator injects scaffold frontend tasks
from the manifest's SCAFFOLD_FRONTEND_TASKS list before the orchestrator
allows the estimation engine to consume the PM output.

This is the gate that prevents zero-frontend output from surviving.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

from src.config.manifest import (
    PM_CONTRACT_RULES,
    DEFAULT_FRONTEND_PACKAGES,
    SCAFFOLD_FRONTEND_TASKS,
    requires_frontend,
)

if TYPE_CHECKING:
    from src.state.schema import PMOutput, BAOutput, PMTask

logger = logging.getLogger(__name__)


# ── Result Types ──────────────────────────────────────────────────────────────

@dataclass
class PMViolation:
    rule_id: str
    detail: str
    is_blocking: bool
    auto_fixed: bool = False
    fix_description: Optional[str] = None


@dataclass
class PMContractResult:
    passed: bool
    violations: list[PMViolation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    auto_fixes_applied: list[str] = field(default_factory=list)

    @property
    def blocking_count(self) -> int:
        return sum(1 for v in self.violations if v.is_blocking and not v.auto_fixed)

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if not v.is_blocking)

    def summary(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        return (
            f"PM Contract {status} | "
            f"blocking={self.blocking_count} | "
            f"warnings={self.warning_count} | "
            f"auto-fixes={len(self.auto_fixes_applied)}"
        )


# ── Validator ─────────────────────────────────────────────────────────────────

def validate_pm_output(
    pm_output: "PMOutput",
    ba_output: Optional["BAOutput"] = None,
) -> PMContractResult:
    """
    Run all PM contract rules against pm_output.
    Applies auto-fixes in place where possible (mutates pm_output lists/dicts).
    Returns PMContractResult.
    """
    violations: list[PMViolation] = []
    warnings: list[str] = []
    auto_fixes: list[str] = []

    project_type = ba_output.project_type if ba_output else "crud_web_app"
    is_full_stack = requires_frontend(project_type)

    task_ids = {t.id for t in pm_output.tasks}

    # ── PM-001: Full-stack projects must have frontend tasks ──────────────────
    if is_full_stack:
        frontend_tasks = [t for t in pm_output.tasks if t.owner == "frontend"]
        if not frontend_tasks:
            # AUTO-FIX: inject scaffold frontend tasks from manifest
            from src.state.schema import PMTask
            injected: list["PMTask"] = []
            for scaffold in SCAFFOLD_FRONTEND_TASKS:
                # Remap dependencies to only those that actually exist
                valid_deps = [d for d in scaffold["dependencies"] if d in task_ids]
                task_data = {**scaffold, "dependencies": valid_deps}
                try:
                    injected.append(PMTask(**task_data))
                    task_ids.add(scaffold["id"])
                except Exception as e:
                    logger.warning("Could not inject scaffold task %s: %s",
                                   scaffold["id"], e)

            pm_output.tasks.extend(injected)

            violations.append(PMViolation(
                rule_id="PM-001",
                detail=(
                    f"Project type '{project_type}' requires frontend tasks but "
                    f"PM generated none."
                ),
                is_blocking=True,
                auto_fixed=True,
                fix_description=f"Injected {len(injected)} scaffold frontend tasks.",
            ))
            auto_fixes.append(
                f"PM-001: Injected {len(injected)} scaffold frontend tasks "
                f"({', '.join(s['id'] for s in SCAFFOLD_FRONTEND_TASKS[:4])})"
            )

    # ── PM-002: Full-stack projects must have frontend packages ───────────────
    if is_full_stack:
        fe_pkgs: dict = pm_output.package_requirements.get("frontend") or {}
        if not fe_pkgs:
            # AUTO-FIX: inject default React packages
            if isinstance(pm_output.package_requirements, dict):
                pm_output.package_requirements["frontend"] = DEFAULT_FRONTEND_PACKAGES
            violations.append(PMViolation(
                rule_id="PM-002",
                detail="Full-stack project has empty package_requirements.frontend.",
                is_blocking=False,
                auto_fixed=True,
                fix_description="Injected default React + Vite + Axios packages.",
            ))
            auto_fixes.append(
                f"PM-002: Injected default frontend packages "
                f"({', '.join(list(DEFAULT_FRONTEND_PACKAGES.keys())[:4])}...)"
            )

    # ── PM-003: All task dependencies must reference valid task IDs ───────────
    for task in pm_output.tasks:
        bad_deps = [d for d in task.dependencies if d not in task_ids]
        if bad_deps:
            # AUTO-FIX: remove dangling dependency references
            original_deps = list(task.dependencies)
            task.dependencies = [d for d in task.dependencies if d in task_ids]
            violations.append(PMViolation(
                rule_id="PM-003",
                detail=(
                    f"Task {task.id} has non-existent dependencies: {bad_deps}"
                ),
                is_blocking=True,
                auto_fixed=True,
                fix_description=f"Removed dangling deps: {bad_deps}",
            ))
            auto_fixes.append(
                f"PM-003: Removed dangling dependencies from {task.id}: {bad_deps}"
            )

    # ── PM-004: Auth login endpoint must exist ────────────────────────────────
    endpoint_paths = [ep.path.lower() for ep in pm_output.api_contract.endpoints]
    has_login = any("auth/login" in p or "login" in p for p in endpoint_paths)
    if not has_login:
        violations.append(PMViolation(
            rule_id="PM-004",
            detail="No authentication login endpoint found in api_contract.endpoints.",
            is_blocking=False,
        ))
        warnings.append("PM-004: Missing auth/login endpoint — add manually or re-run PM agent")

    # ── PM-005: Each BA entity should have at least one POST endpoint ─────────
    if ba_output:
        for entity in ba_output.data_entities:
            entity_name = entity.name.lower().replace(" ", "")
            has_post = any(
                ep.method == "POST" and entity_name in ep.path.lower()
                for ep in pm_output.api_contract.endpoints
            )
            if not has_post:
                warnings.append(
                    f"PM-005: Entity '{entity.name}' has no POST endpoint "
                    f"(Create operation missing)"
                )

    # ── PM-006: Sprint plan must have at least one task ───────────────────────
    if not pm_output.sprint_plan:
        violations.append(PMViolation(
            rule_id="PM-006",
            detail="sprint_plan is empty.",
            is_blocking=True,
        ))
    else:
        total_task_refs = sum(
            len(sprint.get("task_ids", []))
            for sprint in pm_output.sprint_plan
        )
        if total_task_refs == 0:
            violations.append(PMViolation(
                rule_id="PM-006",
                detail="sprint_plan exists but no task_ids assigned to any sprint.",
                is_blocking=True,
            ))

    # ── Compute result ────────────────────────────────────────────────────────
    remaining_blocking = [
        v for v in violations if v.is_blocking and not v.auto_fixed
    ]
    passed = len(remaining_blocking) == 0

    result = PMContractResult(
        passed=passed,
        violations=violations,
        warnings=warnings,
        auto_fixes_applied=auto_fixes,
    )

    if passed:
        logger.info("PM Contract: PASS (%d warnings, %d auto-fixes)",
                    result.warning_count, len(auto_fixes))
    else:
        logger.warning(
            "PM Contract: FAIL — %d blocking violations: %s",
            len(remaining_blocking),
            [v.rule_id for v in remaining_blocking]
        )

    return result
