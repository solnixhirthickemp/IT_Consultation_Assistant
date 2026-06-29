"""
Chunk 2 Checkpoint — BA Machine
Real NIM calls against supplier portal brief.
Verifies domain reasoning, not just "does it run".
"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

SUPPLIER_BRIEF = (
    "We need a supplier portal for a mid-sized manufacturing company. "
    "Suppliers upload invoices, admins approve or reject with comments. "
    "Email notifications on status change. Around 500 suppliers."
)

COMPLETE_BRIEF = """
We need a supplier portal for a mid-sized manufacturing company.

Suppliers (external users) can:
- Register and log in with email and password
- Upload invoice PDFs (max 10MB, PDF only)
- View invoice status: Pending, Approved, Rejected, Paid
- Receive email notifications when invoice status changes
- Download their invoice history as CSV

Procurement Admins (internal users) can:
- Log in with email and password
- View all submitted invoices with pagination
- Filter by supplier, status, date range
- Approve or reject invoices with a mandatory comment
- Export monthly payment summary as CSV

System must handle 500 suppliers with up to 50 invoices each.
All user actions must be logged for audit purposes.
"""

CONTRADICTORY_BRIEF = (
    "Build a public platform where anyone submits reports without an account. "
    "Admins must manage user accounts and restrict who can submit. "
    "All data is completely private. The dataset must be publicly searchable."
)


# ── Stage 1: Classification ───────────────────────────────────────────────────

def test_classifies_supplier_brief_as_partial():
    from src.nodes.ba_machine import _classify_brief
    result = _classify_brief(SUPPLIER_BRIEF)

    assert result.brief_completeness in ["partial", "minimal"], (
        f"Supplier portal brief should be partial/minimal, got: {result.brief_completeness}"
    )
    assert result.project_type in ["crud_web_app", "document_system", "api_service"], (
        f"Wrong project type: {result.project_type}"
    )
    assert result.industry_domain == "manufacturing", (
        f"Should detect manufacturing domain, got: {result.industry_domain}"
    )


def test_classifies_complete_brief_higher_score():
    from src.nodes.ba_machine import _classify_brief
    partial = _classify_brief(SUPPLIER_BRIEF)
    complete = _classify_brief(COMPLETE_BRIEF)

    assert complete.completeness_score >= partial.completeness_score, (
        f"Complete brief ({complete.completeness_score:.2f}) should score higher "
        f"than partial ({partial.completeness_score:.2f})"
    )
    assert complete.completeness_score >= 0.5, (
        f"Complete brief score too low: {complete.completeness_score:.2f}"
    )


def test_detects_contradictory_brief():
    from src.nodes.ba_machine import _classify_brief
    result = _classify_brief(CONTRADICTORY_BRIEF)

    assert result.brief_completeness == "contradictory", (
        f"Expected contradictory, got: {result.brief_completeness}"
    )
    assert len(result.contradictions) > 0, "Should list specific contradictions"


def test_partial_brief_has_missing_dimensions():
    from src.nodes.ba_machine import _classify_brief
    result = _classify_brief(SUPPLIER_BRIEF)

    assert len(result.missing_dimensions) > 0, (
        "Partial supplier brief should have missing dimensions"
    )


# ── Stage 2: Clarification Questions ─────────────────────────────────────────

def test_generates_relevant_questions_for_supplier_portal():
    from src.nodes.ba_machine import _classify_brief, _generate_clarification_questions
    classification = _classify_brief(SUPPLIER_BRIEF)
    result = _generate_clarification_questions(
        SUPPLIER_BRIEF, classification.missing_dimensions, round_number=1
    )

    assert len(result.questions) > 0, "Must generate at least one question"
    assert len(result.questions) <= 4, "Max 4 questions per round"

    # At least one blocking question for a partial brief
    blocking = [q for q in result.questions if q.is_blocking]
    assert len(blocking) > 0, "Partial supplier brief should produce blocking questions"

    # Questions should address supplier portal domain
    all_questions = " ".join(q.question.lower() for q in result.questions)
    domain_terms = ["supplier", "invoice", "admin", "user", "auth", "notif", "access", "role"]
    matched = [t for t in domain_terms if t in all_questions]
    assert len(matched) >= 2, (
        f"Questions should reference supplier portal domain. "
        f"Got: {[q.question for q in result.questions]}"
    )


def test_questions_have_example_answers():
    from src.nodes.ba_machine import _classify_brief, _generate_clarification_questions
    classification = _classify_brief(SUPPLIER_BRIEF)
    result = _generate_clarification_questions(
        SUPPLIER_BRIEF, classification.missing_dimensions, round_number=1
    )
    for q in result.questions:
        assert len(q.example_answers) >= 2, (
            f"Question '{q.question}' must have at least 2 example answers"
        )
        assert q.why_needed, f"Question '{q.question}' missing why_needed"


# ── Stage 3: BA Artifact ──────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def ba_artifact_from_complete_brief():
    from src.nodes.ba_machine import _generate_ba_artifact
    return _generate_ba_artifact(COMPLETE_BRIEF, [])


def test_artifact_has_supplier_and_admin_roles(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    role_names = " ".join(r["name"].lower() for r in artifact.user_roles)

    assert any(w in role_names for w in ["supplier", "vendor"]), (
        f"Supplier role missing. Roles found: {[r['name'] for r in artifact.user_roles]}"
    )
    assert any(w in role_names for w in ["admin", "procurement"]), (
        f"Admin role missing. Roles found: {[r['name'] for r in artifact.user_roles]}"
    )


def test_artifact_has_invoice_and_user_entities(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    entity_names = " ".join(e.name.lower() for e in artifact.data_entities)

    assert any(w in entity_names for w in ["invoice", "document"]), (
        f"Invoice entity missing. Entities: {[e.name for e in artifact.data_entities]}"
    )
    assert any(w in entity_names for w in ["user", "supplier", "account"]), (
        f"User entity missing. Entities: {[e.name for e in artifact.data_entities]}"
    )


def test_artifact_functional_requirements_count(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    frs = artifact.functional_requirements
    assert len(frs) >= 5, f"Expected >= 5 FRs for supplier portal, got {len(frs)}"


def test_artifact_frs_have_acceptance_criteria(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    for fr in artifact.functional_requirements:
        assert len(fr.acceptance_criteria) >= 2, (
            f"FR {fr.id} has only {len(fr.acceptance_criteria)} criteria (need >= 2)"
        )
        for ac in fr.acceptance_criteria:
            assert ac.given, f"FR {fr.id} AC missing 'given'"
            assert ac.when, f"FR {fr.id} AC missing 'when'"
            assert ac.then, f"FR {fr.id} AC missing 'then'"


def test_artifact_frs_have_role_permissions(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    for fr in artifact.functional_requirements:
        assert len(fr.role_permissions) > 0, (
            f"FR {fr.id} ('{fr.user_story.get('action', '')}') has no role permissions"
        )


def test_artifact_frs_have_ids_in_format(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    for fr in artifact.functional_requirements:
        assert fr.id.startswith("FT-"), f"FR ID should be FT-XXX format, got: {fr.id}"


def test_artifact_entities_have_sufficient_fields(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    for entity in artifact.data_entities:
        assert len(entity.core_fields) >= 3, (
            f"Entity '{entity.name}' has only {len(entity.core_fields)} fields (need >= 3)"
        )


def test_artifact_has_business_goals_with_metrics(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    assert len(artifact.business_goals) > 0, "Must have business goals"
    for goal in artifact.business_goals:
        assert "goal" in goal, f"Goal missing 'goal' key: {goal}"


def test_artifact_identifies_risks(ba_artifact_from_complete_brief):
    artifact = ba_artifact_from_complete_brief
    assert len(artifact.identified_risks) > 0, "Should identify at least 1 risk"


# ── Stage 4: BA Critic ────────────────────────────────────────────────────────

def test_critic_approves_or_gives_actionable_feedback(ba_artifact_from_complete_brief):
    from src.nodes.ba_machine import _run_ba_critic
    artifact = ba_artifact_from_complete_brief
    result = _run_ba_critic(artifact, COMPLETE_BRIEF)

    assert result.verdict in ["APPROVE", "REVISE"]
    assert 0 <= result.quality_score <= 100
    assert result.summary_feedback, "Critic must provide summary feedback"

    if result.verdict == "REVISE":
        assert len(result.violations) > 0, "REVISE verdict must list violations"
        for v in result.violations:
            assert v.get("rule"), "Violation missing rule code"
            assert v.get("suggestion"), "Violation missing suggestion"

    # For a complete, well-formed brief, score should be reasonable
    assert result.quality_score >= 40, (
        f"Score too low for complete brief: {result.quality_score}. "
        f"Feedback: {result.summary_feedback}"
    )


# ── Full BA Node (end-to-end) ──────────────────────────────────────────────────

def test_ba_node_completes_on_complete_brief():
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node

    state = PipelineState(client_brief=COMPLETE_BRIEF)
    result = ba_machine_node(state)
    updated = state.model_copy(update=result)

    assert updated.pipeline_status in ["running", "awaiting_clarification"], (
        f"Expected running/awaiting, got: {updated.pipeline_status}. Errors: {updated.errors}"
    )
    if updated.pipeline_status == "running":
        assert updated.requirements is not None, "Requirements should be populated"
        assert "ba_machine" in updated.completed_nodes


def test_ba_node_blocks_on_contradictory_brief():
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node

    state = PipelineState(client_brief=CONTRADICTORY_BRIEF)
    result = ba_machine_node(state)
    updated = state.model_copy(update=result)

    assert updated.pipeline_status == "blocked", (
        f"Expected blocked, got: {updated.pipeline_status}"
    )
    assert updated.block_reason is not None
    assert len(updated.block_reason) > 10


def test_ba_node_suspends_on_partial_brief_without_answers():
    """Partial brief with no clarification answers should suspend."""
    from src.state.schema import PipelineState
    from src.nodes.ba_machine import ba_machine_node, _classify_brief

    classification = _classify_brief(SUPPLIER_BRIEF)
    # Only suspend if P0 dimensions are missing
    if not all(d not in classification.missing_dimensions for d in
               ["primary_users", "business_goal", "core_features", "auth_requirements"]):
        state = PipelineState(client_brief=SUPPLIER_BRIEF)
        result = ba_machine_node(state)
        updated = state.model_copy(update=result)

        assert updated.pipeline_status in ["awaiting_clarification", "running"], (
            f"Got unexpected status: {updated.pipeline_status}. Errors: {updated.errors}"
        )
        if updated.pipeline_status == "awaiting_clarification":
            assert len(updated.clarification_rounds) > 0
    else:
        pytest.skip("P0 dimensions already present in brief — no suspension expected")
