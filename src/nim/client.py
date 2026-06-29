import json
import logging
from typing import Any, Type, TypeVar
from openai import OpenAI
from pydantic import BaseModel

from src.config.settings import settings
from src.config.models import NODE_MODEL_MAP, NODE_TEMPERATURE_MAP
from src.utils.retry import with_exponential_backoff
from src.utils.json_extract import extract_json_from_text

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class NIMClient:
    """OpenAI-compatible client for NVIDIA NIM with retry and Pydantic parsing."""

    def __init__(self):
        self._client = OpenAI(
            base_url=settings.nim_base_url,
            api_key=settings.nvidia_api_key,
            timeout=settings.nim_request_timeout_seconds,
            max_retries=0,  # handled by with_exponential_backoff
        )

    def complete(
        self,
        node_name: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: Type[T] | None = None,
    ) -> "str | T":
        model = NODE_MODEL_MAP.get(node_name, "meta/llama-3.3-70b-instruct")
        temperature = NODE_TEMPERATURE_MAP.get(node_name, 0.3)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        # Token caps tuned for the throttled free tier (~7-10 tok/s). Smaller caps
        # mean each call finishes well inside the request timeout. Quality is
        # slightly reduced but the pipeline completes reliably for a live demo.
        # Structured-JSON nodes (ba_artifact, pm_agent) must have enough headroom
        # to CLOSE their JSON or parsing fails. The prompts are trimmed to keep the
        # actual output well under these caps so generation also finishes in time.
        if node_name == "ba_artifact":
            max_tokens = 4096
        elif node_name == "pm_agent":
            max_tokens = 4096
        elif node_name in {"code_backend", "code_frontend", "docs_agent"}:
            max_tokens = 1800
        else:
            max_tokens = 1200

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_schema is not None:
            kwargs["response_format"] = {"type": "json_object"}

        def _call():
            logger.debug(f"NIM call: node={node_name} model={model}")
            response = self._client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content
            if content is None:
                raise ValueError(f"NIM returned null content for node={node_name}")
            logger.debug(f"NIM response: {len(content)} chars")
            return content

        raw = with_exponential_backoff(_call, max_retries=settings.nim_max_retries)

        if response_schema is None:
            return raw

        return self._parse_response(raw, response_schema, node_name)

    def _parse_response(self, raw: str, schema: Type[T], node_name: str) -> T:
        json_str = extract_json_from_text(raw)
        try:
            data = json.loads(json_str)
            return schema.model_validate(data)
        except Exception as e:
            logger.error(
                f"Schema parse failed for {node_name}: {e}\nRaw (first 500): {raw[:500]}"
            )
            raise ValueError(
                f"NIM response for {node_name} could not be parsed into "
                f"{schema.__name__}: {e}"
            ) from e


# Singleton
nim = NIMClient()
