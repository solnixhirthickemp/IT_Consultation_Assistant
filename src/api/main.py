import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.state.schema import PipelineState
from src.state.store import save_state, load_state

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_event_queues: dict[str, asyncio.Queue] = {}


def get_queue(project_id: str) -> asyncio.Queue:
    if project_id not in _event_queues:
        _event_queues[project_id] = asyncio.Queue(maxsize=200)
    return _event_queues[project_id]


async def emit(project_id: str, event_type: str, **data):
    payload = {"type": event_type, "ts": int(time.time() * 1000), **data}
    await get_queue(project_id).put(payload)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    _event_queues.clear()


app = FastAPI(title="IT Consultant AI Solution Builder", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class StartRequest(BaseModel):
    brief: str

class AnswerRequest(BaseModel):
    answers: list[str]


# ── Orchestrator helpers ──────────────────────────────────────────────────────

from src.orchestrator.checkpoint import (
    write_checkpoint, node_is_complete, clear_checkpoints, get_pipeline_progress,
)
from src.validators.ba_contract import validate_ba_output
from src.validators.pm_contract import validate_pm_output


async def _advance_state(
    project_id: str,
    state: PipelineState,
    node: str,
    updates: dict,
) -> PipelineState:
    """
    Orchestrator-only state writer.
    Applies node output updates + sets lifecycle metadata + persists + returns new state.
    Nodes NEVER call this directly — only the orchestrator does.
    """
    lifecycle = {
        "completed_nodes": state.completed_nodes + [node],
        "pipeline_status": "running",
        "current_node": node,
    }
    new_state = state.model_copy(update={**updates, **lifecycle})
    save_state(project_id, new_state)
    return new_state


# ── Granular pipeline runner (Orchestrator v2) ────────────────────────────────

async def run_pipeline_async(project_id: str, state: PipelineState):
    """
    Orchestrator: the single owner of all pipeline lifecycle state.

    Design principles (Architecture v2):
      • Nodes are pure workers — they return data dicts, never write lifecycle state.
      • The orchestrator is the ONLY writer of: pipeline_status, current_node,
        completed_nodes. This is enforced by having nodes not return those keys.
      • Checkpoints wrap every node. If a node has a 'completed' checkpoint AND
        the state already has its output, the node is skipped (idempotent restart).
      • Contract validators run BETWEEN stages. Violations are logged as SSE
        events. Auto-fixes are applied in place before the next stage consumes.
      • Brain is rebuilt via typed BrainContext (fixes answer-indexing bug).
    """
    loop = asyncio.get_running_loop()

    async def thread(fn):
        return await loop.run_in_executor(None, fn)

    async def step(agent: str, num: int, label: str, msg: str):
        await emit(project_id, "agent_step", agent=agent, step=num, label=label, message=msg)

    async def finding(agent: str, num: int, key: str, value: str):
        await emit(project_id, "agent_finding", agent=agent, step=num, key=key, value=value)

    async def step_done(agent: str, num: int, summary: str):
        await emit(project_id, "agent_step_done", agent=agent, step=num, summary=summary)

    async def validator_event(stage: str, result_summary: str, fixes: list[str]):
        """Emit contract validation result as an SSE event."""
        await emit(
            project_id, "contract_validated",
            stage=stage,
            result=result_summary,
            auto_fixes=fixes,
        )

    try:
        from src.nodes.ba_machine import (
            _classify_brief, _generate_clarification_questions,
            _generate_ba_artifact, _run_ba_critic, all_p0_answered,
        )
        from src.nodes.pm_machine import _generate_pm_output, _run_pm_critic
        from src.nodes.estimation import estimation_node
        from src.nodes.docs_machine import docs_machine_node
        from src.utils.agent_loader import load_agent_prompt
        from src.utils.brain import synthesize_brain, inject_brain
        from src.config.settings import settings as cfg

        # ── BA MACHINE ────────────────────────────────────────────────────────
        # Skip if: completed checkpoint exists AND requirements already in state

        ba_skipped = node_is_complete(project_id, "ba_machine") and state.requirements
        if ba_skipped:
            logger.info("BA Machine: checkpoint complete — skipping")
            await emit(project_id, "agent_skipped", agent="ba_machine",
                       message="Resuming from checkpoint — BA requirements already complete.")
        else:
            write_checkpoint(project_id, "ba_machine", "started")
            await emit(project_id, "agent_start", agent="ba_machine",
                       title="Business Analyst", steps=4,
                       message="Analyzing your project brief...")

            # Build enriched brief using correctly-indexed clarification answers
            current_brief = state.client_brief
            clarification_answers = list(state.clarification_answers)
            clarification_rounds = list(state.clarification_rounds)

            if clarification_answers:
                enrichment = "\n\n--- CLIENT CLARIFICATION ANSWERS ---"
                # Use enumerated answers mapped to questions (not round-indexed)
                q_idx = 0
                for rnd in clarification_rounds:
                    for q in rnd.questions:
                        if q_idx < len(clarification_answers):
                            enrichment += (
                                f"\n[{q.dimension}] Q: {q.question}\n"
                                f"   A: {clarification_answers[q_idx]}"
                            )
                        q_idx += 1
                current_brief += enrichment

            # Step 1 — Classify
            await step("ba_machine", 1, "Brief Classification",
                       "Analyzing project type, domain, and completeness...")
            classification = await thread(
                lambda: _classify_brief(current_brief, state.project_brain)
            )
            state = state.model_copy(update={"brief_classification": classification})

            await finding("ba_machine", 1, "Project Type",
                          classification.project_type.replace("_", " ").title())
            await finding("ba_machine", 1, "Industry Domain",
                          classification.industry_domain.title())
            await finding("ba_machine", 1, "Brief Completeness",
                          classification.brief_completeness.upper())
            if classification.missing_dimensions:
                await finding("ba_machine", 1, "Missing Info",
                              ", ".join(classification.missing_dimensions[:4]))
            await step_done("ba_machine", 1,
                            f"{classification.project_type} | confidence: {classification.confidence}")

            # Contradictory brief — hard stop (orchestrator writes status)
            if classification.brief_completeness == "contradictory":
                state = state.model_copy(update={
                    "pipeline_status": "blocked",
                    "current_node": "ba_machine",
                    "block_reason": f"Contradictions: {'; '.join(classification.contradictions)}",
                })
                save_state(project_id, state)
                write_checkpoint(project_id, "ba_machine", "failed",
                                 meta={"reason": "contradictory_brief"})
                await emit(project_id, "pipeline_blocked", reason=state.block_reason)
                return

            # Step 2 — Clarification (if missing P0 info and no answers yet)
            needs_clarification = (
                not all_p0_answered(classification.missing_dimensions)
                and not clarification_answers
            )

            if needs_clarification:
                await step("ba_machine", 2, "Requirements Elicitation",
                           f"Generating targeted questions for: {', '.join(classification.missing_dimensions[:3])}...")
                questions = await thread(
                    lambda: _generate_clarification_questions(
                        current_brief, classification.missing_dimensions, 1,
                        state.project_brain, ""
                    )
                )
                clarification_rounds.append(questions)
                # Orchestrator writes awaiting_clarification
                state = state.model_copy(update={
                    "clarification_rounds": clarification_rounds,
                    "pipeline_status": "awaiting_clarification",
                    "current_node": "ba_machine",
                })
                save_state(project_id, state)

                q_list = [
                    {"question": q.question, "dimension": q.dimension,
                     "why_needed": q.why_needed, "example_answers": q.example_answers}
                    for q in questions.questions
                ]
                await step_done("ba_machine", 2,
                                f"{len(q_list)} clarifying questions — waiting for client")
                await emit(project_id, "clarification_needed",
                           round=1, questions=q_list,
                           message="I need a few more details to build accurate requirements.")
                return  # suspend — will resume when /answer called

            # Step 3 — Generate BA Artifact
            await step("ba_machine", 3, "Requirements Document",
                       f"Building functional requirements, data entities, and business rules "
                       f"from {len(clarification_answers)} clarification answers...")
            artifact = await thread(
                lambda: _generate_ba_artifact(current_brief, clarification_answers)
            )
            await finding("ba_machine", 3, "Functional Requirements",
                          str(len(artifact.functional_requirements)))
            await finding("ba_machine", 3, "Data Entities",
                          str(len(artifact.data_entities)))
            await finding("ba_machine", 3, "Business Goals",
                          str(len(artifact.business_goals)))
            await finding("ba_machine", 3, "Estimated Complexity",
                          artifact.estimated_complexity.upper())
            await step_done("ba_machine", 3,
                            f"{len(artifact.functional_requirements)} FRs | {len(artifact.data_entities)} entities")

            # Step 4 — BA Critic (LLM quality review)
            await step("ba_machine", 4, "Quality Review",
                       "Critic checking 16 rules: format, business logic, PM-readiness...")
            critic = await thread(lambda: _run_ba_critic(artifact, state.client_brief))
            await finding("ba_machine", 4, "Critic Verdict", critic.verdict)
            await finding("ba_machine", 4, "Quality Score", f"{critic.quality_score:.0f}/100")
            await finding("ba_machine", 4, "Violations", str(len(critic.violations)))
            await step_done("ba_machine", 4, f"Score: {critic.quality_score:.0f}/100 | {critic.verdict}")

            # ── BA CONTRACT VALIDATION (code-based, between stages) ───────────
            ba_result = validate_ba_output(
                artifact,
                classification=classification,
                clarification_answers=clarification_answers,
            )
            await validator_event(
                stage="ba_machine",
                result_summary=ba_result.summary(),
                fixes=ba_result.auto_fixes_applied,
            )
            if not ba_result.passed:
                blocking = [v for v in ba_result.violations if v.is_blocking and not v.auto_fixed]
                logger.warning("BA contract: %d blocking violations — continuing with warnings",
                               len(blocking))
                for v in blocking:
                    await emit(project_id, "contract_violation",
                               stage="ba_machine", rule=v.rule_id, detail=v.detail)

            # ── Orchestrator: rebuild brain + advance state ────────────────────
            interim_state = state.model_copy(update={
                "brief_classification": classification,
                "clarification_rounds": clarification_rounds,
                "clarification_answers": clarification_answers,
                "requirements": artifact,
            })
            new_brain = synthesize_brain(interim_state)
            state = await _advance_state(project_id, state, "ba_machine", {
                "requirements": artifact,
                "project_brain": new_brain,
                "brief_classification": classification,
                "clarification_rounds": clarification_rounds,
            })
            write_checkpoint(project_id, "ba_machine", "completed")
            await emit(project_id, "agent_complete", agent="ba_machine",
                       summary=(
                           f"{len(artifact.functional_requirements)} requirements | "
                           f"{len(artifact.data_entities)} entities | "
                           f"{artifact.estimated_complexity} complexity"
                       ))

        # ── PM MACHINE ────────────────────────────────────────────────────────

        pm_skipped = node_is_complete(project_id, "pm_machine") and state.tasks
        if pm_skipped:
            logger.info("PM Machine: checkpoint complete — skipping")
            await emit(project_id, "agent_skipped", agent="pm_machine",
                       message="Resuming from checkpoint — PM plan already complete.")
        else:
            write_checkpoint(project_id, "pm_machine", "started")
            await emit(project_id, "agent_start", agent="pm_machine",
                       title="Project Manager", steps=3,
                       message="Translating requirements into a technical execution plan...")

            fr_count = len(state.requirements.functional_requirements) if state.requirements else 0

            # Step 1 — Generate PM output (with manifest-derived constraints)
            await step("pm_machine", 1, "Task Planning",
                       f"Creating tasks for {fr_count} functional requirements "
                       f"(manifest constraints injected)...")
            pm_output = await thread(lambda: _generate_pm_output(state))
            fe_count = sum(1 for t in pm_output.tasks if t.owner == "frontend")
            await finding("pm_machine", 1, "Tasks Created", str(len(pm_output.tasks)))
            await finding("pm_machine", 1, "Frontend Tasks", str(fe_count))
            await finding("pm_machine", 1, "Sprints", str(len(pm_output.sprint_plan)))
            await finding("pm_machine", 1, "API Endpoints",
                          str(len(pm_output.api_contract.endpoints)))
            await finding("pm_machine", 1, "Database",
                          pm_output.database_choice.get("type", "PostgreSQL"))
            await step_done("pm_machine", 1,
                            f"{len(pm_output.tasks)} tasks ({fe_count} frontend) | "
                            f"{len(pm_output.api_contract.endpoints)} endpoints")

            # ── PM CONTRACT VALIDATION (code-based, applies auto-fixes) ───────
            pm_result = validate_pm_output(pm_output, ba_output=state.requirements)
            await validator_event(
                stage="pm_machine",
                result_summary=pm_result.summary(),
                fixes=pm_result.auto_fixes_applied,
            )
            if pm_result.auto_fixes_applied:
                fe_count_after = sum(1 for t in pm_output.tasks if t.owner == "frontend")
                await finding("pm_machine", 1, "Frontend Tasks (after auto-fix)",
                              str(fe_count_after))
                await finding("pm_machine", 1, "Auto-fixes Applied",
                              str(len(pm_result.auto_fixes_applied)))
            if pm_result.warnings:
                for w in pm_result.warnings[:3]:
                    await emit(project_id, "contract_warning", stage="pm_machine", detail=w)

            # Step 2 — PM Critic (LLM review)
            await step("pm_machine", 2, "Quality Review",
                       "Checking 100% FR coverage, REST conventions, pinned versions...")
            pm_critic = await thread(lambda: _run_pm_critic(pm_output, state))
            await finding("pm_machine", 2, "Critic Verdict", pm_critic.verdict)
            await finding("pm_machine", 2, "Quality Score",
                          f"{pm_critic.quality_score:.0f}/100")
            await finding("pm_machine", 2, "Blocking Issues",
                          str(pm_critic.blocking_violation_count))
            await step_done("pm_machine", 2,
                            f"Score: {pm_critic.quality_score:.0f}/100 | {pm_critic.verdict}")

            # ── Orchestrator: rebuild brain + advance state ────────────────────
            new_brain = synthesize_brain(state.model_copy(update={"tasks": pm_output}))
            state = await _advance_state(project_id, state, "pm_machine", {
                "tasks": pm_output,
                "project_brain": new_brain,
            })
            write_checkpoint(project_id, "pm_machine", "completed")
            await emit(project_id, "agent_complete", agent="pm_machine",
                       summary=(
                           f"{len(pm_output.tasks)} tasks | "
                           f"{len(pm_output.sprint_plan)} sprints | "
                           f"{len(pm_output.api_contract.endpoints)} API endpoints"
                       ))

        # ── ESTIMATION ENGINE ─────────────────────────────────────────────────

        est_skipped = node_is_complete(project_id, "estimation") and state.estimation
        if est_skipped:
            logger.info("Estimation: checkpoint complete — skipping")
            await emit(project_id, "agent_skipped", agent="estimation",
                       message="Resuming from checkpoint — estimation already complete.")
        else:
            write_checkpoint(project_id, "estimation", "started")
            await emit(project_id, "agent_start", agent="estimation",
                       title="Estimation Engine", steps=1,
                       message="Running rules-based effort and cost estimation...")

            await step("estimation", 1, "Effort Calculation",
                       f"Calculating hours for {len(state.tasks.tasks)} tasks using complexity rules...")
            est_updates = await thread(lambda: estimation_node(state))
            estimation = est_updates.get("estimation")

            if estimation:
                await finding("estimation", 1, "Total Hours (with buffer)",
                              f"{estimation.total_hours:.0f}h")
                await finding("estimation", 1, "Cost Range",
                              f"${estimation.total_cost_low:,.0f} – ${estimation.total_cost_high:,.0f}")
                await finding("estimation", 1, "Risk Buffer", f"{estimation.risk_buffer_pct}%")
                await finding("estimation", 1, "Confidence",
                              estimation.confidence.upper())
                await finding("estimation", 1, "Critical Path Tasks",
                              str(len(estimation.critical_path_task_ids)))
                await step_done("estimation", 1,
                                f"{estimation.total_hours:.0f}h | "
                                f"${estimation.total_cost_low:,.0f}–${estimation.total_cost_high:,.0f}")

            # Orchestrator advances state (estimation_node only returns data updates)
            state = await _advance_state(project_id, state, "estimation",
                                         {k: v for k, v in est_updates.items()
                                          if k not in {"pipeline_status", "current_node",
                                                        "completed_nodes"}})
            write_checkpoint(project_id, "estimation", "completed")
            await emit(project_id, "agent_complete", agent="estimation",
                       summary=estimation.summary_note if estimation else "Estimation complete")

        # ── DOCS MACHINE ──────────────────────────────────────────────────────

        docs_skipped = node_is_complete(project_id, "docs_machine") and state.documentation
        if docs_skipped:
            logger.info("Docs Machine: checkpoint complete — skipping")
            await emit(project_id, "agent_skipped", agent="docs_machine",
                       message="Resuming from checkpoint — documentation already complete.")
        else:
            write_checkpoint(project_id, "docs_machine", "started")
            await emit(project_id, "agent_start", agent="docs_machine",
                       title="Docs Machine", steps=8,
                       message="Generating professional consultant deliverables...")

            # Rebuild brain one final time so docs has the full context
            state = state.model_copy(update={
                "project_brain": synthesize_brain(state)
            })

            await step("docs_machine", 1, "Executive Summary", "Writing executive summary...")
            await step("docs_machine", 2, "Statement of Work", "Writing statement of work...")
            await step("docs_machine", 3, "Technical Architecture",
                       "Documenting architecture using confirmed tech stack...")
            await step("docs_machine", 4, "Effort Estimation Table",
                       "Building estimation breakdown table...")
            await step("docs_machine", 5, "Risk Register", "Compiling risk register...")
            await step("docs_machine", 6, "Technology Recommendation",
                       "Writing technology recommendation...")
            await step("docs_machine", 7, "API Reference",
                       "Generating API reference documentation...")
            await step("docs_machine", 8, "README", "Writing project README...")

            # docs_machine_node is a pure worker — no lifecycle writes
            docs_updates = await thread(lambda: docs_machine_node(state))

            if "errors" in docs_updates and docs_updates["errors"]:
                logger.warning("Docs Machine returned errors: %s", docs_updates["errors"])

            from src.state.schema import DocsOutput
            docs = docs_updates.get("documentation")
            if docs:
                for doc_key in [
                    "executive_summary", "statement_of_work", "technical_architecture",
                    "effort_estimation_table", "risk_register", "technology_recommendation",
                    "api_reference", "readme"
                ]:
                    content = getattr(docs, doc_key, "")
                    char_count = len(content)
                    preview = content[:120].replace("\n", " ")
                    await emit(project_id, "doc_ready",
                               doc=doc_key,
                               title=doc_key.replace("_", " ").title(),
                               char_count=char_count,
                               preview=preview)
                    _doc_keys = list(DocsOutput.model_fields.keys())
                    _step_num = (_doc_keys.index(doc_key) + 1) if doc_key in _doc_keys else 1
                    await step_done("docs_machine", _step_num,
                                    f"{doc_key.replace('_', ' ').title()} ready ({char_count} chars)")

            # ── Orchestrator: final state write — status = "complete" ─────────
            # This is the ONLY place in the entire pipeline that sets "complete".
            final_state = state.model_copy(update={
                "documentation": docs,
                "completed_nodes": state.completed_nodes + ["docs_machine"],
                "pipeline_status": "complete",       # ← orchestrator-exclusive write
                "current_node": None,                # ← pipeline is done; no active node
            })
            save_state(project_id, final_state)
            state = final_state

            write_checkpoint(project_id, "docs_machine", "completed")
            await emit(project_id, "agent_complete", agent="docs_machine",
                       summary="8 professional deliverables generated")

        # ── Pipeline complete ─────────────────────────────────────────────────
        progress = get_pipeline_progress(project_id)
        await emit(project_id, "pipeline_complete",
                   message="Analysis complete. All deliverables ready.",
                   checkpoints=progress,
                   completed_nodes=state.completed_nodes)

    except Exception as e:
        logger.exception("Pipeline error for %s: %s", project_id, e)
        error_state = state.model_copy(update={
            "pipeline_status": "error",
            "errors": state.errors + [{"node": state.current_node or "unknown", "error": str(e)}],
        })
        save_state(project_id, error_state)
        await emit(project_id, "pipeline_error", error=str(e))




# ── Routes ────────────────────────────────────────────────────────────────────

@app.post("/api/pipeline/start")
async def start_pipeline(req: StartRequest):
    if not req.brief.strip():
        raise HTTPException(400, "Brief cannot be empty")
    project_id = str(uuid.uuid4())
    state = PipelineState(client_brief=req.brief.strip(), project_id=project_id)
    save_state(project_id, state)
    get_queue(project_id)
    asyncio.create_task(run_pipeline_async(project_id, state))
    return {"project_id": project_id, "status": "started"}


@app.post("/api/pipeline/{project_id}/retry")
async def retry_pipeline(project_id: str):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    # Keep checkpoints for completed nodes so they skip on resume
    updated = state.model_copy(update={"pipeline_status": "running", "errors": []})
    save_state(project_id, updated)
    _event_queues.pop(project_id, None)
    get_queue(project_id)
    asyncio.create_task(run_pipeline_async(project_id, updated))
    return {"status": "retrying", "project_id": project_id,
            "completed_nodes": updated.completed_nodes}


@app.post("/api/pipeline/{project_id}/answer")
async def submit_answers(project_id: str, req: AnswerRequest):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    if state.pipeline_status != "awaiting_clarification":
        raise HTTPException(400, f"Not awaiting clarification (status={state.pipeline_status})")
    updated = state.model_copy(update={
        "clarification_answers": state.clarification_answers + req.answers,
        "pipeline_status": "running",
    })
    save_state(project_id, updated)
    asyncio.create_task(run_pipeline_async(project_id, updated))
    return {"status": "resumed", "project_id": project_id}


@app.get("/api/pipeline/{project_id}/stream")
async def stream_events(project_id: str):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    queue = get_queue(project_id)

    async def generate() -> AsyncGenerator[str, None]:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=25.0)
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") in ("pipeline_complete", "pipeline_error", "pipeline_blocked"):
                    break
            except asyncio.TimeoutError:
                yield 'data: {"type":"heartbeat"}\n\n'
            except Exception as e:
                yield f'data: {{"type":"error","error":"{e}"}}\n\n'
                break

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/pipeline/{project_id}/status")
async def get_status(project_id: str):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    return {"project_id": project_id, "status": state.pipeline_status,
            "completed_nodes": state.completed_nodes, "errors": state.errors}


@app.get("/api/pipeline/{project_id}/docs")
async def get_docs(project_id: str):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    if not state.documentation:
        raise HTTPException(404, "Documents not ready")
    return state.documentation.model_dump()


@app.get("/api/pipeline/{project_id}/state")
async def get_full_state(project_id: str):
    state = load_state(project_id)
    if not state:
        raise HTTPException(404, "Project not found")
    return state.model_dump()


# ── Static UI ────────────────────────────────────────────────────────────────
import os
UI_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ui")
if os.path.exists(UI_DIR):
    app.mount("/static", StaticFiles(directory=UI_DIR), name="static")

    @app.get("/")
    async def serve_ui():
        return FileResponse(os.path.join(UI_DIR, "index.html"))
