"""
Checkpoint System
=================
Per-node, file-based checkpoints stored in the system temp directory.

Design:
  • Each node writes a checkpoint BEFORE it runs (status=started) and
    AFTER it completes successfully (status=completed).
  • The orchestrator reads checkpoints BEFORE dispatching a node.
  • If a node has a "completed" checkpoint AND the pipeline state already
    contains its output, the orchestrator skips it entirely.
  • This makes individual nodes idempotent: restarting the server
    mid-pipeline resumes from the last completed node.

Storage layout:
  $TEMP/it_solution_builder_checkpoints/
    {project_id}/
      ba_machine.json
      pm_machine.json
      estimation.json
      docs_machine.json
"""
from __future__ import annotations

import json
import logging
import tempfile
from datetime import datetime, UTC
from pathlib import Path
from typing import Optional

from src.config.manifest import CHECKPOINT_DIR_NAME

logger = logging.getLogger(__name__)

_CHECKPOINT_ROOT = Path(tempfile.gettempdir()) / CHECKPOINT_DIR_NAME


def _checkpoint_path(project_id: str, node: str) -> Path:
    return _CHECKPOINT_ROOT / project_id / f"{node}.json"


def _ensure_dir(project_id: str) -> None:
    (_CHECKPOINT_ROOT / project_id).mkdir(parents=True, exist_ok=True)


# ── Write ─────────────────────────────────────────────────────────────────────

def write_checkpoint(
    project_id: str,
    node: str,
    status: str,          # "started" | "completed" | "failed"
    meta: Optional[dict] = None,
) -> None:
    """Write (or overwrite) a checkpoint file for this node."""
    _ensure_dir(project_id)
    path = _checkpoint_path(project_id, node)

    now = datetime.now(UTC).isoformat()
    payload: dict = {
        "node": node,
        "project_id": project_id,
        "status": status,
        "updated_at": now,
    }

    # Preserve started_at from existing checkpoint if we're updating to completed
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if "started_at" in existing:
                payload["started_at"] = existing["started_at"]
        except Exception:
            pass

    if status == "started" and "started_at" not in payload:
        payload["started_at"] = now
    if status == "completed":
        payload["completed_at"] = now
    if meta:
        payload["meta"] = meta

    try:
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        logger.debug("Checkpoint written: %s/%s → %s", project_id, node, status)
    except Exception as e:
        logger.error("Failed to write checkpoint %s/%s: %s", project_id, node, e)


# ── Read ──────────────────────────────────────────────────────────────────────

def read_checkpoint(project_id: str, node: str) -> Optional[dict]:
    """Return the checkpoint dict for this node, or None if it doesn't exist."""
    path = _checkpoint_path(project_id, node)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Could not read checkpoint %s/%s: %s", project_id, node, e)
        return None


def node_is_complete(project_id: str, node: str) -> bool:
    """Return True only if this node has a 'completed' checkpoint on disk."""
    cp = read_checkpoint(project_id, node)
    return cp is not None and cp.get("status") == "completed"


def node_has_started(project_id: str, node: str) -> bool:
    """Return True if a started or completed checkpoint exists."""
    cp = read_checkpoint(project_id, node)
    return cp is not None and cp.get("status") in {"started", "completed"}


# ── Utility ───────────────────────────────────────────────────────────────────

def list_checkpoints(project_id: str) -> list[dict]:
    """Return all checkpoint records for a project in stage order."""
    dir_path = _CHECKPOINT_ROOT / project_id
    if not dir_path.exists():
        return []
    result = []
    for f in sorted(dir_path.glob("*.json")):
        try:
            result.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            pass
    return result


def clear_checkpoints(project_id: str) -> None:
    """Delete all checkpoint files for this project (called on retry)."""
    dir_path = _CHECKPOINT_ROOT / project_id
    if not dir_path.exists():
        return
    for f in dir_path.glob("*.json"):
        try:
            f.unlink()
        except Exception as e:
            logger.warning("Could not delete checkpoint %s: %s", f.name, e)
    logger.info("Checkpoints cleared for project %s", project_id)


def get_pipeline_progress(project_id: str) -> dict[str, str]:
    """Return a {node: status} summary for all checkpoints of this project."""
    return {
        cp["node"]: cp.get("status", "unknown")
        for cp in list_checkpoints(project_id)
        if "node" in cp
    }
