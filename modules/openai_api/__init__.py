"""Публичный интерфейс OpenAI-совместимого API-клиента."""

from modules.openai_api.completion_options import (
    CompletionOptions,
    completion_from_parts,
    get_completion_preset,
)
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
    'CompletionOptions',
    'OpenAIAPIError',
    'OpenAIConfigurationError',
    'OpenAIInputError',
    'OpenAIRequestCancelledError',
    'OpenAITransientAPIError',
    'chat_completion',
    'chat_completion_with_retries',
    'completion_from_parts',
    'get_completion_preset',
    'list_models',
    'list_providers',
]
