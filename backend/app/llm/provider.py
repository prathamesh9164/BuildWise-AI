"""Configurable LLM provider abstraction (Groq preferred, OpenAI compatible)."""

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from app.core.config import Settings, get_settings

SUPPORTED_MODELS: dict[str, set[str]] = {
    "groq": {
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "mixtral-8x7b-32768",
        "gemma2-9b-it",
        "qwen/qwen3-32b",
    },
    "openai": {
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4.1-mini",
        "gpt-4.1",
    },
}


class LLMConfigurationError(ValueError):
    """Raised when LLM provider configuration or model ID is invalid."""


def validate_provider_config(
    settings: Settings | None = None,
) -> tuple[str, str, bool, bool]:
    """Validate provider/model config without making live API calls or exposing keys.

    Returns (provider, model_id, model_supported, api_key_configured).
    """
    cfg = settings or get_settings()
    provider = cfg.llm_provider.strip().lower()
    if provider not in SUPPORTED_MODELS:
        raise LLMConfigurationError(
            f"Unsupported LLM_PROVIDER '{cfg.llm_provider}'. Supported: {', '.join(sorted(SUPPORTED_MODELS))}."
        )

    if provider == "groq":
        model_id = cfg.groq_model.strip()
        api_key_configured = bool(cfg.groq_api_key and cfg.groq_api_key.strip())
    else:
        model_id = cfg.openai_model.strip()
        api_key_configured = bool(cfg.openai_api_key and cfg.openai_api_key.strip())

    model_supported = model_id in SUPPORTED_MODELS[provider]
    if not model_supported and not cfg.allow_custom_llm_model:
        raise LLMConfigurationError(
            f"Model '{model_id}' is not in supported {provider} models: "
            f"{sorted(SUPPORTED_MODELS[provider])}. Set ALLOW_CUSTOM_LLM_MODEL=true to override."
        )

    return provider, model_id, model_supported, api_key_configured


def get_chat_model(settings: Settings | None = None) -> BaseChatModel:
    """Lazily instantiate the configured LangChain chat model (no calls at startup)."""
    cfg = settings or get_settings()
    provider, model_id, _, api_key_configured = validate_provider_config(cfg)

    if not api_key_configured:
        raise LLMConfigurationError(
            f"API key for LLM_PROVIDER='{provider}' is not configured."
        )

    if provider == "groq":
        return ChatGroq(
            api_key=cfg.groq_api_key,  # type: ignore[arg-type]
            model=model_id,
            temperature=cfg.llm_temperature,
            timeout=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )

    return ChatOpenAI(
        api_key=cfg.openai_api_key,  # type: ignore[arg-type]
        model=model_id,
        temperature=cfg.llm_temperature,
        timeout=cfg.llm_timeout_seconds,
        max_retries=cfg.llm_max_retries,
    )
