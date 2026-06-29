"""
LangGraph pipeline — orchestrates all 4 agent nodes with conditional routing.

Flow:
  START → ba_machine → [awaiting_clarification | blocked | pm_machine]
                                                              ↓
                                                        pm_machine
                                                              ↓
                                                         estimation
                                                              ↓
                                                        docs_machine → END
"""
from langgraph.graph import StateGraph, END
from src.state.schema import PipelineState
from src.nodes.ba_machine import ba_machine_node
from src.nodes.pm_machine import pm_machine_node
from src.nodes.estimation import estimation_node
from src.nodes.docs_machine import docs_machine_node


def _route_after_ba(state: PipelineState) -> str:
    if state.pipeline_status == "awaiting_clarification":
        return "awaiting_clarification"
    if state.pipeline_status in ("blocked", "error"):
        return "end"
    return "pm_machine"


def _route_after_pm(state: PipelineState) -> str:
    if state.pipeline_status in ("blocked", "error"):
        return "end"
    return "estimation"


def _route_after_estimation(state: PipelineState) -> str:
    if state.pipeline_status in ("blocked", "error"):
        return "end"
    return "docs_machine"


def build_pipeline() -> StateGraph:
    workflow = StateGraph(PipelineState)

    workflow.add_node("ba_machine", ba_machine_node)
    workflow.add_node("pm_machine", pm_machine_node)
    workflow.add_node("estimation", estimation_node)
    workflow.add_node("docs_machine", docs_machine_node)

    workflow.set_entry_point("ba_machine")

    workflow.add_conditional_edges(
        "ba_machine",
        _route_after_ba,
        {
            "awaiting_clarification": END,  # pipeline pauses; resumed via /answer endpoint
            "pm_machine": "pm_machine",
            "end": END,
        },
    )

    workflow.add_conditional_edges(
        "pm_machine",
        _route_after_pm,
        {
            "estimation": "estimation",
            "end": END,
        },
    )

    workflow.add_conditional_edges(
        "estimation",
        _route_after_estimation,
        {
            "docs_machine": "docs_machine",
            "end": END,
        },
    )

    workflow.add_edge("docs_machine", END)

    return workflow.compile()


# Singleton compiled graph
pipeline = build_pipeline()
