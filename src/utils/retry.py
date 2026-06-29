import time
import logging
from typing import TypeVar, Callable

logger = logging.getLogger(__name__)
T = TypeVar("T")


def with_exponential_backoff(
    fn: Callable[[], T],
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
) -> T:
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as e:
            last_exception = e
            error_str = str(e).lower()

            is_retryable = (
                "429" in error_str
                or "rate limit" in error_str
                or "502" in error_str
                or "503" in error_str
                or "timeout" in error_str
                or "timed out" in error_str
                or "readtimeout" in error_str
                or "apitimeouterror" in type(e).__name__.lower()
                # LLM returned malformed / truncated JSON — retry may produce valid output
                or "no valid json" in error_str
                or "could not be parsed" in error_str
                or "json" in error_str and "decode" in error_str
            )

            if not is_retryable or attempt == max_retries:
                raise

            delay = min(base_delay * (2 ** attempt), max_delay)
            logger.warning(
                f"Retryable error on attempt {attempt + 1}/{max_retries}: {e}. "
                f"Retrying in {delay}s."
            )
            time.sleep(delay)

    raise last_exception
