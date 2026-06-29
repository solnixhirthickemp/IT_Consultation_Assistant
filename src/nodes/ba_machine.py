import logging
from src.state.schema import (
    PipelineState, BriefClassification, ClarificationRound,
    BAOutput, BACriticOutput,
)
from src.nim.client import nim
from src.utils.agent_loader import load_agent_prompt
from src.utils.brain import synthesize_brain, inject_brain
from src.config.settings import settings

logger = logging.getLogger(__name__)

# Dimension weights for completeness scoring
DIMENSION_WEIGHTS = {
    "primary_users":       10,   # P0 blocking
    "business_goal":       10,   # P0 blocking
    "core_features":       10,   # P0 blocking
    "auth_requirements":    8,   # P0 blocking
    "data_entities":        6,   # P1
    "integration_points":   5,   # P1
    "scale_expectations":   4,   # P2
    "non_functional_reqs":  3,   # P2
    "out_of_scope":         3,   # P2
}
TOTAL_WEIGHT = sum(DIMENSION_WEIGHTS.values())
P0_DIMENSIONS = {"primary_users", "business_goal", "core_features", "auth_requirements"}

BA_CRITIC_RULES = """
You are a BA Output Critic for an IT consultant tool. Evaluate the requirements document.
Temperature is 0.0 — be deterministic and strict.

RULES TO CHECK:
FORMAT:
  REQ_IS_TECHNICAL_IMPLEMENTATION  - requirement names a technology (React, PostgreSQL, etc.)
  REQ_IS_VAGUE_UNMEASURABLE        - "system should be fast" with no metric
  MISSING_ACCEPTANCE_CRITERIA      - functional requirement has fewer than 2 Given/When/Then criteria
  USER_STORY_FORMAT_VIOLATED       - not "As a X, I can Y, so that Z"
  DATA_ENTITY_MISSING_FIELDS       - entity has fewer than 3 core fields
  CONTRADICTION_BETWEEN_REQS       - two requirements conflict each other
  ACTOR_MISSING_FROM_ACTION        - action described but no user role named

BUSINESS LOGIC:
  BUSINESS_GOAL_NOT_MEASURABLE     - goal has no metric or success criteria
  ROLE_PERMISSION_UNDEFINED        - user role mentioned but access level not stated
  MISSING_NEGATIVE_FLOW            - happy path defined but no failure/error path
  NOTIFICATION_TRIGGER_MISSING     - notifications mentioned but trigger not defined
  EDGE_CASE_COVERAGE_LOW           - fewer than 1 edge case per 4 requirements

PM-READINESS:
  FT_TOO_LARGE_FOR_SPRINT          - XL requirement with no breakdown hint
  DEPENDENCY_NOT_CAPTURED          - FT implies another FT must exist but it is missing
  MISSING_CRUD_OPERATION           - entity mentioned but create/read/update/delete not stated
  ACCEPTANCE_CRITERIA_NOT_TESTABLE - criteria cannot be verified with a test case

Score >= 70 AND no blocking violations → APPROVE. Otherwise → REVISE.

Respond ONLY with JSON — no preamble:
{
  "verdict": "APPROVE" or "REVISE",
  "violations": [
    {
      "rule": "RULE_CODE",
      "location": "FT-001 or section name",
      "evidence": "exact quote",
      "suggestion": "specific fix",
      "blocking": true or false
    }
  ],
  "quality_score": 0-100,
  "approve_threshold": 70,
  "summary_feedback": "one paragraph of actionable feedback"
}
"""


def compute_completeness_score(missing: list[str]) -> float:
    missing_weight = sum(DIMENSION_WEIGHTS.get(d, 0) for d in missing)
    return (TOTAL_WEIGHT - missing_weight) / TOTAL_WEIGHT


def all_p0_answered(missing: list[str]) -> bool:
    return not any(d in missing for d in P0_DIMENSIONS)


# ── Stage 1: Classify ─────────────────────────────────────────────────────────

def _classify_brief(brief: str, project_brain: str = "") -> BriefClassification:
    base = """
You are a Brief Classification Engine for an IT consultant tool.
Analyze the project brief and classify it. Respond ONLY with JSON — no other text.

{
  "project_type": one of [crud_web_app|data_pipeline|api_service|ml_application|realtime_system|document_system|ecommerce|social_platform|unknown],
  "industry_domain": one of [finance|healthcare|logistics|retail|education|manufacturing|hr|legal|real_estate|generic],
  "brief_completeness": one of [complete|partial|minimal|contradictory],
  "missing_dimensions": array from [primary_users|business_goal|core_features|data_entities|auth_requirements|integration_points|scale_expectations|non_functional_reqs|out_of_scope|existing_constraints],
  "contradictions": array of conflicting statements (empty if none),
  "confidence": one of [high|medium|low],
  "completeness_score": float 0.0 to 1.0
}

Rules:
- "complete": has users, features, constraints, and goals clearly stated
- "partial": has core idea but missing 1-3 critical dimensions
- "minimal": just an idea, needs full elicitation
- "contradictory": has conflicting statements
"""
    system_prompt = inject_brain(base, project_brain)
    return nim.complete(
        node_name="ba_classifier",
        system_prompt=system_prompt,
        user_prompt=f"Project Brief:\n\n{brief}",
        response_schema=BriefClassification,
    )


# ── Stage 2: Clarification Questions ─────────────────────────────────────────

def _generate_clarification_questions(
    brief: str,
    missing: list[str],
    round_number: int,
    project_brain: str = "",
    clarification_history: str = "",
) -> ClarificationRound:
    base = """
You are a Senior Business Analyst generating clarifying questions for an IT consultant project.
Respond ONLY with JSON — no other text.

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
- Maximum 4 questions per round
- P0 blocking dimensions (primary_users, business_goal, core_features, auth_requirements) MUST be asked first if missing
- Questions must be specific and answerable — not "Tell me about users"
- can_proceed_without_answers = true only if all remaining missing dimensions are P2
"""
    system_prompt = inject_brain(base, project_brain)
    history_section = f"\nPREVIOUS Q&A HISTORY (do not repeat these questions):\n{clarification_history}" if clarification_history else ""
    user_prompt = f"""
Project Brief:
{brief}
{history_section}

Missing Dimensions (must address):
{', '.join(missing)}

Round: {round_number}
Generate targeted questions to resolve the most critical missing information.
"""
    return nim.complete(
        node_name="ba_clarification",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=ClarificationRound,
    )


# ── Stage 3: BA Artifact ──────────────────────────────────────────────────────

def _generate_ba_artifact(brief: str, answers: list[str], critic_feedback: str | None = None) -> BAOutput:
    system_prompt = load_agent_prompt("01_business_analyst.md")

    context = brief
    if answers:
        context += "\n\n--- CLARIFICATION ANSWERS ---\n" + "\n".join(answers)
    if critic_feedback:
        context += f"\n\n--- CRITIC FEEDBACK (fix these issues) ---\n{critic_feedback}"

    user_prompt = f"""
Generate a complete requirements document. Output ONLY valid JSON. No preamble, no explanation.

EXACT JSON structure required:
{{
  "project_title": "string",
  "project_type": "string",
  "industry_domain": "string",
  "problem_statement": "string",
  "system_description": "string",
  "business_goals": [{{"goal": "string", "metric": "string"}}],
  "user_roles": [{{"name": "string", "description": "string", "type": "internal or external"}}],
  "functional_requirements": [
    {{
      "id": "FT-001",
      "user_story": {{"actor": "string", "action": "string", "benefit": "string"}},
      "business_direction": {{"trigger": "string", "process": "string", "outcome": "string", "failure_outcome": "string"}},
      "role_permissions": [{{"role": "string", "can_perform": true, "can_view": true, "can_modify": false, "can_delete": false}}],
      "acceptance_criteria": [
        {{"given": "string", "when": "string", "then": "string", "is_edge_case": false}}
      ],
      "priority": "P0_must or P1_should or P2_could",
      "complexity": "XS or S or M or L or XL",
      "depends_on": ["FT-001"],
      "enables": ["FT-003"],
      "data_entities_affected": ["Invoice"],
      "implied_endpoints": ["POST /invoices"],
      "notification_triggered": false,
      "testable_signal": "string describing how to verify this requirement"
    }}
  ],
  "non_functional_requirements": [{{"category": "string", "requirement": "string", "metric": "string"}}],
  "data_entities": [
    {{
      "name": "string",
      "description": "string",
      "core_fields": [{{"name": "string", "type": "string", "required": true, "unique": false}}],
      "relationships": [{{"target_entity": "string", "type": "one_to_many", "description": "string"}}]
    }}
  ],
  "explicit_out_of_scope": ["string"],
  "phase2_candidates": ["string"],
  "technical_constraints": ["string"],
  "business_constraints": ["string"],
  "open_assumptions": ["string"],
  "identified_risks": [{{"risk": "string", "impact": "string", "likelihood": "string", "mitigation": "string"}}],
  "recommended_mvp_scope": ["FT-001", "FT-002"],
  "estimated_complexity": "small or medium or large or xlarge"
}}

Generate EXACTLY 3 functional_requirements and EXACTLY 2 data_entities — no more.
Each functional_requirement MUST have at least 2 acceptance_criteria.
Keep all string fields concise (one sentence each) so the JSON stays compact.

Brief + Context:
{context}
"""
    return nim.complete(
        node_name="ba_artifact",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=BAOutput,
    )


# ── Stage 4: BA Critic ────────────────────────────────────────────────────────

def _run_ba_critic(artifact: BAOutput, brief: str) -> BACriticOutput:
    return nim.complete(
        node_name="ba_critic",
        system_prompt=BA_CRITIC_RULES,
        user_prompt=f"""
Original Brief:
{brief}

BA Output to Review:
{artifact.model_dump_json(indent=2)}
""",
        response_schema=BACriticOutput,
    )


# ── Main BA Node ──────────────────────────────────────────────────────────────

def ba_machine_node(state: PipelineState) -> dict:
    """
    LangGraph node: BA Machine.
    Stages: classify → clarify (suspend for human) → artifact → critic loop.
    Returns partial state update dict.
    """
    logger.info(f"BA Machine starting — project {state.project_id}")
    updates: dict = {"current_node": "ba_machine"}

    try:
        # Stage 1: Classify
        classification = _classify_brief(state.client_brief, state.project_brain)
        updates["brief_classification"] = classification
        logger.info(
            f"Brief classified: {classification.brief_completeness} "
            f"({classification.project_type}, {classification.industry_domain}) "
            f"score={classification.completeness_score:.2f}"
        )

        # Hard stop on contradictions
        if classification.brief_completeness == "contradictory":
            updates["pipeline_status"] = "blocked"
            updates["block_reason"] = (
                f"Brief has contradictions: {'; '.join(classification.contradictions)}"
            )
            updates["blocking_node"] = "ba_machine"
            return updates

        # Stage 2: Clarification loop
        clarification_rounds = list(state.clarification_rounds)
        clarification_answers = list(state.clarification_answers)
        current_brief = state.client_brief
        round_num = len(clarification_rounds)

        # Build clarification history for context continuity
        def _build_clarification_history() -> str:
            history = []
            for i, rnd in enumerate(clarification_rounds):
                for q in rnd.questions:
                    history.append(f"Round {rnd.round_number} Q: {q.question}")
                    if i < len(clarification_answers):
                        history.append(f"  Client answered: {clarification_answers[i]}")
            return "\n".join(history)

        while (
            not all_p0_answered(classification.missing_dimensions)
            and round_num < settings.max_ba_clarification_rounds
        ):
            round_num += 1
            questions = _generate_clarification_questions(
                current_brief,
                classification.missing_dimensions,
                round_num,
                project_brain=state.project_brain,
                clarification_history=_build_clarification_history(),
            )
            clarification_rounds.append(questions)
            updates["clarification_rounds"] = clarification_rounds

            logger.info(
                f"BA clarification round {round_num}: "
                f"{len(questions.questions)} questions generated"
            )

            # If answers were pre-provided (resume after human input), merge them
            if len(clarification_answers) >= round_num:
                answer_text = clarification_answers[round_num - 1]
                current_brief += f"\n\n[Round {round_num} clarification answers]: {answer_text}"
                classification = _classify_brief(current_brief)
                if all_p0_answered(classification.missing_dimensions):
                    break
            else:
                # No answers yet — suspend and wait for client input
                updates["pipeline_status"] = "awaiting_clarification"
                updates["clarification_rounds"] = clarification_rounds
                logger.info("BA Machine suspended — awaiting clarification answers from client")
                return updates

            if questions.can_proceed_without_answers:
                break

        updates["clarification_rounds"] = clarification_rounds
        updates["pipeline_status"] = "running"

        # Stage 3 + 4: Artifact + Critic loop
        revision_count = state.ba_revision_count
        artifact = None
        critic_feedback = state.ba_critic_feedback

        while revision_count <= settings.max_ba_critic_revisions:
            artifact = _generate_ba_artifact(current_brief, clarification_answers, critic_feedback)

            critic_result = _run_ba_critic(artifact, state.client_brief)
            logger.info(
                f"BA Critic revision {revision_count}: "
                f"verdict={critic_result.verdict} score={critic_result.quality_score}"
            )

            if critic_result.verdict == "APPROVE":
                break

            revision_count += 1
            critic_feedback = critic_result.summary_feedback

            if revision_count > settings.max_ba_critic_revisions:
                logger.warning("BA max revisions reached — using best available artifact")
                break

        new_brain = synthesize_brain(
            state.model_copy(update={
                "brief_classification": classification,
                "clarification_rounds": clarification_rounds,
                "clarification_answers": clarification_answers,
                "requirements": artifact,
            })
        )

        updates.update({
            "requirements": artifact,
            "ba_revision_count": revision_count,
            "ba_critic_feedback": critic_feedback,
            "project_brain": new_brain,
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
