"""Thin wrapper around a LangChain chat model with validated, structured output."""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal, Protocol, TypeVar

from langchain_core.prompt_values import PromptValue
from pydantic import BaseModel, ValidationError
from tenacity import (
    Retrying,
    retry_if_exception_type,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model was unreachable or did not return a valid answer."""


class LLMClient(Protocol):
    model_name: str

    def generate(self, prompt: PromptValue, schema: type[T]) -> T: ...


class LangChainClient:
    def __init__(self, chat_model: Any, model_name: str, max_retries: int):
        self.model_name = model_name
        self._chat_model = chat_model
        self._max_retries = max_retries

    def generate(self, prompt: PromptValue, schema: type[T]) -> T:
        structured = self._chat_model.with_structured_output(schema)
        retrying = Retrying(
            stop=stop_after_attempt(self._max_retries + 1),
            wait=wait_exponential_jitter(initial=0.5, max=8),
            # Bad keys and unknown models do not get better by trying again.
            retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(_Permanent),
            reraise=True,
        )
        try:
            return retrying(self._attempt, structured, prompt, schema)
        except Exception as exc:
            # The message may contain request details, so only the type is logged.
            cause = exc.__cause__ or exc
            logger.warning("LLM request failed: %s", type(cause).__name__)
            raise LLMError(type(cause).__name__) from exc

    @staticmethod
    def _attempt(structured: Any, prompt: PromptValue, schema: type[T]) -> T:
        try:
            result = structured.invoke(prompt)
        except Exception as exc:
            if _is_permanent(exc):
                raise _Permanent from exc
            raise
        if result is None:
            raise ValueError("The model returned no structured output")
        return result if isinstance(result, schema) else schema.model_validate(result)


class _Permanent(Exception):
    pass


def _is_permanent(exc: Exception) -> bool:
    if isinstance(exc, ValidationError):
        return False
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int):
        return status in {400, 401, 403, 404}
    message = str(exc)
    return any(m in message for m in ("API_KEY_INVALID", "PERMISSION_DENIED", "NOT_FOUND"))


@dataclass(frozen=True)
class LLMState:
    status: Literal["ready", "missing_key", "unusable", "switched_off"]
    provider: str | None = None
    model: str | None = None
    # Name of the variable to set, never its value.
    missing_setting: str | None = None


_PROVIDER_NAMES = {
    "google_genai": "Google Gemini", "openai": "OpenAI", "anthropic": "Anthropic",
}  # fmt: skip


def llm_state(settings: Settings) -> LLMState:
    """What the settings page says about the AI provider. Makes no request."""
    if settings.llm_provider == "none":
        return LLMState("switched_off")
    name = _PROVIDER_NAMES.get(settings.llm_provider, settings.llm_provider)
    if not settings.llm_configured:
        return LLMState("missing_key", name, settings.llm_model, "GEMINI_API_KEY")
    if build_llm_client(settings) is None:
        return LLMState("unusable", name, settings.llm_model)
    return LLMState("ready", name, settings.llm_model)


@lru_cache
def get_llm_client() -> LLMClient | None:
    """The configured client, or None when no provider is configured."""
    return build_llm_client(get_settings())


def build_llm_client(settings: Settings) -> LLMClient | None:
    if not settings.llm_configured:
        return None
    options: dict[str, Any] = {
        "temperature": 0.2,
        "timeout": settings.llm_timeout_seconds,
        "max_retries": 1,  # retries are handled above, for every provider alike
    }
    if settings.llm_provider == "google_genai":
        assert settings.gemini_api_key is not None
        options["google_api_key"] = settings.gemini_api_key.get_secret_value()
    try:
        from langchain.chat_models import init_chat_model

        model = init_chat_model(settings.llm_model, model_provider=settings.llm_provider, **options)
    except Exception as exc:  # unknown provider, missing integration package or key
        logger.error("LLM provider %s is unusable: %s", settings.llm_provider, type(exc).__name__)
        return None
    return LangChainClient(model, settings.llm_model, settings.llm_max_retries)
