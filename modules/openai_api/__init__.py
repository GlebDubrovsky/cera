"""Публичный интерфейс OpenAI-совместимого API-клиента."""

from modules.openai_api.retry import OpenAIRequestCancelledError, chat_completion_with_retries
from modules.openai_api.service import (
    OpenAIAPIError,
    OpenAIInputError,
    OpenAITransientAPIError,
    chat_completion,
    list_models,
)
from modules.openai_api.settings import OpenAIConfigurationError, list_providers

__all__ = [
    'OpenAIAPIError',
    'OpenAIConfigurationError',
    'OpenAIInputError',
    'OpenAIRequestCancelledError',
    'OpenAITransientAPIError',
    'chat_completion',
    'chat_completion_with_retries',
    'list_models',
    'list_providers',
]
