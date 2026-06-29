"""
ProjectBrain — backward-compatible delegation layer.

The heavy lifting now lives in src/brain/context.py (typed BrainContext).
This module is kept so existing callers (ba_machine, pm_machine, etc.)
continue to work unchanged — they import synthesize_brain / inject_brain
from here, and we delegate to the new implementation.

DO NOT add new logic here. All brain assembly logic belongs in context.py.
"""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.state.schema import PipelineState

from src.brain.context import build_brain_context, inject_brain_context


def synthesize_brain(state: "PipelineState") -> str:
    """
    Build the shared project context string injected into every agent prompt.

    Delegates to BrainContext.build() which fixes the answer-indexing bug:
    answers are now mapped to questions by a global index (not round index),
    so all four distinct client answers appear correctly in the brain string.
    """
    ctx = build_brain_context(state)
    return ctx.to_prompt_string()


def inject_brain(system_prompt: str, project_brain: str) -> str:
    """Prepend brain context string to any system prompt."""
    return inject_brain_context(system_prompt, project_brain)
