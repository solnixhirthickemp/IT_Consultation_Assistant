"""
BA Contract Validator
=====================
Pure Python — no LLM calls. Runs after BA artifact generation.

Every rule here corresponds to a ContractRule declared in manifest.py.
The validator checks the BA output against those rules and returns:
  • A list of violations (rule_id, detail, is_blocking)
  • Auto-fix suggestions where auto_fixable=True
  • An overall passed/failed decision (only blocking violations fail)

The orchestrator calls this before allowing the PM agent to consume BA output.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

from src.config.manifest import BA_CONTRACT_RULES, ContractRule

if TYPE_CHECKING:
    from src.state.schema import BAOutput, BriefClassification

logger = logging.getLogger(__name__)


# ── Result Types ──────────────────────────────────────────────────────────────

@dataclass
class BAViolation:
    rule_id: str
    detail: str
    is_blocking: bool
    auto_fixed: bool = False
    fix_description: Optional[str] = None


@dataclass
class BAContractResult:
    passed: bool                           # False only if blocking violations remain
    violations: list[BAViolation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    auto_fixes_applied: list[str] = field(default_factory=list)

    @property
    def blocking_count(self) -> int:
        return sum(1 for v in self.violations if v.is_blocking and not v.auto_fixed)

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if not v.is_blocking)

    def summary(self) -> str:
        if self.passed:
            status = "PASS"
        else:
            status = "FAIL"
        return (
            f"BA Contract {status} | "
            f"blocking={self.blocking_count} | "
            f"warnings={self.warning_count} | "
            f"auto-fixes={len(self.auto_fixes_applied)}"
        )


# ── Validator ─────────────────────────────────────────────────────────────────

def validate_ba_output(
    ba_output: "BAOutput",
    classification: Optional["BriefClassification"] = None,
    clarification_answers: Optional[list[str]] = None,
) -> BAContractResult:
    """
    Run all BA contract rules against ba_output.
    Applies auto-fixes in place where possible (mutates ba_output fields via dict).
    Returns BAContractResult describing what passed, failed, and was fixed.
    """
    violations: list[BAViolation] = []
    warnings: list[str] = []
    auto_fixes: list[str] = []

    entity_names = {e.name.lower().strip() for e in ba_output.data_entities}

    # ── BA-001: All FT entity refs must exist in data_entities ────────────────
    for fr in ba_output.functional_requirements:
        for ref_entity in fr.data_entities_affected:
            if ref_entity.lower().strip() not in entity_names:
                violations.append(BAViolation(
                    rule_id="BA-001",
                    detail=(
                        f"{fr.id} references entity '{ref_entity}' which is not "
                        f"defined in data_entities. Defined entities: "
                        f"{sorted(entity_names)}"
                    ),
                    is_blocking=True,
                ))

    # ── BA-002: Notification triggers must have recipients ────────────────────
    first_role = (
        ba_output.user_roles[0].get("name", "Owner")
        if ba_output.user_roles else "Owner"
    )
    for fr in ba_output.functional_requirements:
        if fr.notification_triggered and not fr.notification_recipients:
            # AUTO-FIX: add the first user role as recipient
            fr.notification_recipients.append(first_role)
            violations.append(BAViolation(
                rule_id="BA-002",
                detail=(
                    f"{fr.id} has notification_triggered=True but no recipients."
                ),
                is_blocking=False,
                auto_fixed=True,
                fix_description=f"Added '{first_role}' as default recipient.",
            ))
            auto_fixes.append(
                f"BA-002: Added '{first_role}' as notification recipient for {fr.id}"
            )

    # ── BA-003: Minimum 5 functional requirements ─────────────────────────────
    fr_count = len(ba_output.functional_requirements)
    if fr_count < 5:
        violations.append(BAViolation(
            rule_id="BA-003",
            detail=f"Only {fr_count} functional requirements generated (minimum: 5).",
            is_blocking=True,
        ))

    # ── BA-004: Minimum 3 data entities ──────────────────────────────────────
    entity_count = len(ba_output.data_entities)
    if entity_count < 3:
        violations.append(BAViolation(
            rule_id="BA-004",
            detail=f"Only {entity_count} data entities generated (minimum: 3).",
            is_blocking=True,
        ))

    # ── BA-005: Each entity must have 3+ core fields ─────────────────────────
    for entity in ba_output.data_entities:
        if len(entity.core_fields) < 3:
            violations.append(BAViolation(
                rule_id="BA-005",
                detail=(
                    f"Entity '{entity.name}' has only {len(entity.core_fields)} "
                    f"core fields (minimum: 3)."
                ),
                is_blocking=False,
            ))

    # ── BA-006: Each FT must have 2+ acceptance criteria ─────────────────────
    for fr in ba_output.functional_requirements:
        if len(fr.acceptance_criteria) < 2:
            violations.append(BAViolation(
                rule_id="BA-006",
                detail=(
                    f"{fr.id} has only {len(fr.acceptance_criteria)} acceptance "
                    f"criteria (minimum: 2)."
                ),
                is_blocking=False,
            ))

    # ── BA-007: Stated requirements must land somewhere ───────────────────────
    if clarification_answers:
        # Keywords that hint at deferred requirements
        DEFERRED_HINTS = ["excel", "export", "mobile", "app", "later", "future"]
        all_scope = " ".join([
            *ba_output.phase2_candidates,
            *ba_output.explicit_out_of_scope,
        ]).lower()

        for ans in clarification_answers:
            ans_lower = ans.lower()
            for hint in DEFERRED_HINTS:
                if hint in ans_lower and hint not in all_scope:
                    # AUTO-FIX: add to phase2_candidates
                    candidate = f"Feature mentioned in clarification: '{ans[:80]}'"
                    if candidate not in ba_output.phase2_candidates:
                        ba_output.phase2_candidates.append(candidate)
                        auto_fixes.append(
                            f"BA-007: Added deferred requirement to phase2_candidates: {hint}"
                        )
                    break

    # ── Compute result ────────────────────────────────────────────────────────
    remaining_blocking = [
        v for v in violations if v.is_blocking and not v.auto_fixed
    ]
    passed = len(remaining_blocking) == 0

    result = BAContractResult(
        passed=passed,
        violations=violations,
        warnings=warnings,
        auto_fixes_applied=auto_fixes,
    )

    if passed:
        logger.info("BA Contract: PASS (%d warnings, %d auto-fixes)",
                    result.warning_count, len(auto_fixes))
    else:
        logger.warning(
            "BA Contract: FAIL — %d blocking violations: %s",
            len(remaining_blocking),
            [v.rule_id for v in remaining_blocking]
        )

    return result
