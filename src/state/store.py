import logging
import json
import os
import tempfile
from pathlib import Path
from src.config.settings import settings

logger = logging.getLogger(__name__)

_client = None
_using_file_store = False

# File-based fallback — survives server reloads (unlike in-process fakeredis)
_FILE_STORE_DIR = Path(tempfile.gettempdir()) / "it_solution_builder_state"


def _file_path(project_id: str) -> Path:
    return _FILE_STORE_DIR / f"{project_id}.json"


def get_redis():
    global _client, _using_file_store
    if _client is not None:
        return _client
    try:
        import redis
        r = redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
        r.ping()
        _client = r
        logger.info("Connected to Redis at %s", settings.redis_url)
    except Exception:
        _using_file_store = True
        logger.warning("Redis unavailable — using file-based store at %s", _FILE_STORE_DIR)
        _FILE_STORE_DIR.mkdir(parents=True, exist_ok=True)
        _client = "file"
    return _client


def save_state(project_id: str, state) -> None:
    backend = get_redis()
    if backend == "file":
        try:
            _file_path(project_id).write_text(state.model_dump_json(), encoding="utf-8")
        except Exception as e:
            logger.error("File state save failed for %s: %s", project_id, e)
            raise
    else:
        try:
            backend.set(project_id, state.model_dump_json(), ex=settings.redis_ttl_seconds)
        except Exception as e:
            logger.error("State save failed for %s: %s", project_id, e)
            raise


def load_state(project_id: str):
    from src.state.schema import PipelineState
    backend = get_redis()
    if backend == "file":
        try:
            fp = _file_path(project_id)
            if not fp.exists():
                return None
            return PipelineState.model_validate_json(fp.read_text(encoding="utf-8"))
        except Exception as e:
            logger.error("File state load failed for %s: %s", project_id, e)
            return None
    else:
        try:
            raw = backend.get(project_id)
            if raw is None:
                return None
            return PipelineState.model_validate_json(raw)
        except Exception as e:
            logger.error("State load failed for %s: %s", project_id, e)
            return None


def delete_state(project_id: str) -> None:
    backend = get_redis()
    if backend == "file":
        try:
            _file_path(project_id).unlink(missing_ok=True)
        except Exception as e:
            logger.error("File state delete failed for %s: %s", project_id, e)
    else:
        try:
            backend.delete(project_id)
        except Exception as e:
            logger.error("State delete failed for %s: %s", project_id, e)


def list_projects() -> list[str]:
    backend = get_redis()
    if backend == "file":
        try:
            return [f.stem for f in _FILE_STORE_DIR.glob("*.json") if len(f.stem) == 36]
        except Exception:
            return []
    else:
        try:
            return [k for k in backend.keys("*") if len(k) == 36]
        except Exception:
            return []
