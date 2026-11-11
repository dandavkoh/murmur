"""The ONLY way to the LLM (docs/architecture.md §6): LiteLLM, configured purely via settings."""

import logging
import os
import re
from functools import cache
from pathlib import Path
from typing import Any

# litellm would otherwise load a `.env` into os.environ on import (DEV mode); config = Settings only
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")

import litellm  # noqa: E402
from pydantic import BaseModel, ValidationError

from app.config import get_settings

logger = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).parent / "prompts"
# `<think>…</think>`, or only the closing tag when the chat template already opened the block
_THINK_RE = re.compile(r"<think>.*?</think>|^.*?</think>", re.DOTALL)
_REPAIR_PROMPT = (
    "Your previous answer was not valid. Problem: {problem}\n"
    "Answer again with ONLY the corrected JSON object, nothing else."
)
MAX_PROBLEM_LEN = 1000
DEFAULT_TEMPERATURE = 0.1  # low: facts, not prose; change via LLM_EXTRA_PARAMS (null = send none)


class LLMError(Exception):
    """The model did not deliver usable JSON, even after the repair retry."""


@cache
def load_prompt(name: str) -> str:
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")


def count_tokens(text: str) -> int:
    """Token estimate for the configured model (litellm falls back to a generic tokenizer)."""
    return litellm.token_counter(model=get_settings().llm_model, text=text)


def strip_think(text: str) -> str:
    return _THINK_RE.sub("", text).strip()


def _json_part(text: str) -> str:
    """The outermost JSON object in `text` (models add code fences or a sentence around it)."""
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if 0 <= start < end else text


def _parse[T: BaseModel](raw: str, schema: type[T]) -> T:
    return schema.model_validate_json(_json_part(strip_think(raw)))


async def _ask(messages: list[dict[str, Any]]) -> str:
    s = get_settings()
    kwargs: dict[str, Any] = {
        "temperature": DEFAULT_TEMPERATURE,
        **(s.llm_extra_params or {}),  # may replace the temperature; the settings below always win
        "model": s.llm_model,
        "messages": messages,
        "api_base": s.llm_api_base,
        # a keyless OpenAI-compatible server still needs *some* key for the client library
        "api_key": s.llm_api_key or "not-needed",
        "max_tokens": s.llm_max_output_tokens,
        "timeout": s.llm_timeout_seconds,
        "drop_params": True,  # parameters this model does not support are dropped, not an error
    }
    if s.llm_extra_body:
        kwargs["extra_body"] = s.llm_extra_body  # passed through unchanged
    response = await litellm.acompletion(**kwargs)
    choice = response.choices[0] if response.choices else None
    content = (choice.message.content or "") if choice else ""
    if not content or (choice and choice.finish_reason != "stop"):
        # e.g. "length" with no content after reasoning: max_tokens or thinking budget too small
        usage = getattr(response, "usage", None)
        logger.warning(
            "LLM answer incomplete (finish_reason=%s, completion_tokens=%s, content_chars=%d)",
            choice.finish_reason if choice else None,
            getattr(usage, "completion_tokens", None),
            len(content),
        )
    return content


async def complete_json[T: BaseModel](messages: list[dict[str, Any]], schema: type[T]) -> T:
    """Ask for a JSON object matching `schema`; one repair retry that shows the model its error."""
    raw = await _ask(messages)
    try:
        return _parse(raw, schema)
    except (ValidationError, ValueError) as exc:
        problem = str(exc)[
            :MAX_PROBLEM_LEN
        ]  # sent back to the model only: it echoes its own output
        logger.warning("LLM answer failed validation (%s), retrying once", type(exc).__name__)
        repair = [
            *messages,
            {"role": "assistant", "content": strip_think(raw)},
            {"role": "user", "content": _REPAIR_PROMPT.format(problem=problem)},
        ]
    try:
        return _parse(await _ask(repair), schema)
    except (ValidationError, ValueError) as exc:
        raise LLMError(f"invalid JSON after repair retry ({type(exc).__name__})") from exc
