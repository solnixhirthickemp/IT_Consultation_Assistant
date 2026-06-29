"""
Estimation Engine — fully rules-based, no LLM required.
Deterministic: same input always produces same output.
"""
import logging
from src.state.schema import PipelineState, EstimationOutput, TaskEstimate
from src.config.settings import settings
from src.utils.brain import synthesize_brain

logger = logging.getLogger(__name__)

HOURS_MAP = {
    "XS": 2.0,
    "S":  6.0,
    "M":  16.0,
    "L":  40.0,
    "XL": 80.0,
}

RATE_MAP = {
    "backend":   (settings.rate_backend_low,  settings.rate_backend_high),
    "frontend":  (settings.rate_frontend_low, settings.rate_frontend_high),
    "devops":    (settings.rate_devops_low,   settings.rate_devops_high),
    "fullstack": (settings.rate_backend_low,  settings.rate_backend_high),
}

RISK_BUFFER_PCT = 20

# Critical path heuristics — tasks in these categories are usually blocking
CRITICAL_PATH_OWNERS = {"devops"}
CRITICAL_PATH_PRIORITIES = {"P0"}


def estimation_node(state: PipelineState) -> dict:
    logger.info(f"Estimation Engine starting — project {state.project_id}")
    updates: dict = {"current_node": "estimation"}

    try:
        if not state.tasks:
            raise ValueError("Estimation requires PM output — tasks not found in state")

        tasks = state.tasks.tasks
        breakdown: list[TaskEstimate] = []
        total_hours = 0.0
        total_cost_low = 0.0
        total_cost_high = 0.0
        critical_path_ids: list[str] = []

        for task in tasks:
            hours = HOURS_MAP.get(task.complexity, 16.0)
            rate_low, rate_high = RATE_MAP.get(task.owner, (50.0, 100.0))
            cost_low = hours * rate_low
            cost_high = hours * rate_high

            is_critical = (
                task.owner in CRITICAL_PATH_OWNERS
                or task.priority in CRITICAL_PATH_PRIORITIES
                or bool(task.dependencies)  # tasks with dependencies are on critical path
            )

            estimate = TaskEstimate(
                task_id=task.id,
                task_title=task.title,
                owner=task.owner,
                complexity=task.complexity,
                hours=hours,
                cost_low=cost_low,
                cost_high=cost_high,
                is_critical_path=is_critical,
            )
            breakdown.append(estimate)
            total_hours += hours
            total_cost_low += cost_low
            total_cost_high += cost_high

            if is_critical:
                critical_path_ids.append(task.id)

        # Apply risk buffer
        buffered_hours = total_hours * (1 + RISK_BUFFER_PCT / 100)
        buffered_cost_low = total_cost_low * (1 + RISK_BUFFER_PCT / 100)
        buffered_cost_high = total_cost_high * (1 + RISK_BUFFER_PCT / 100)

        # Confidence based on requirements completeness
        task_count = len(tasks)
        if task_count < 5:
            confidence = "low"
        elif task_count < 15:
            confidence = "medium"
        else:
            confidence = "high"

        summary = (
            f"{task_count} tasks estimated. "
            f"Base effort: {total_hours:.0f}h. "
            f"With {RISK_BUFFER_PCT}% risk buffer: {buffered_hours:.0f}h. "
            f"Cost range: ${buffered_cost_low:,.0f}–${buffered_cost_high:,.0f}. "
            f"Critical path has {len(critical_path_ids)} tasks."
        )

        estimation = EstimationOutput(
            total_hours=buffered_hours,
            total_cost_low=buffered_cost_low,
            total_cost_high=buffered_cost_high,
            confidence=confidence,
            risk_buffer_pct=RISK_BUFFER_PCT,
            critical_path_task_ids=critical_path_ids,
            breakdown=breakdown,
            summary_note=summary,
        )

        logger.info(f"Estimation complete: {buffered_hours:.0f}h, ${buffered_cost_low:,.0f}–${buffered_cost_high:,.0f}")

        new_brain = synthesize_brain(state.model_copy(update={"estimation": estimation}))

        updates.update({
            "estimation": estimation,
            "project_brain": new_brain,
            "completed_nodes": state.completed_nodes + ["estimation"],
            "pipeline_status": "running",
        })
        return updates

    except Exception as e:
        logger.exception(f"Estimation Engine error: {e}")
        return {
            **updates,
            "errors": state.errors + [{"node": "estimation", "error": str(e)}],
            "pipeline_status": "error",
        }
