"""Настройки OpenAI-совместимого API; секреты читаются только из окружения."""

from __future__ import annotations

from dataclasses import dataclass
import re
import os
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class OpenAISettings:
    """Параметры подключения, необходимые для одного chat completion-запроса."""

    api_key: str
    base_url: str
    default_model: str
    timeout_seconds: float
    provider_id: str = 'default'
    provider_name: str = 'Провайдер по умолчанию'


class OpenAIConfigurationError(ValueError):
    """Настройки OpenAI-совместимого API отсутствуют или имеют неверный формат."""


def _provider_ids() -> list[str]:
    configured = [item.strip().lower() for item in os.getenv('OPENAI_PROVIDERS', '').split(',') if item.strip()]
    if configured:
        if any(not re.fullmatch(r'[a-z0-9_-]{1,40}', item) for item in configured):
            raise OpenAIConfigurationError('OPENAI_PROVIDERS содержит недопустимый идентификатор.')
        return list(dict.fromkeys(configured))
    default_provider = os.getenv('OPENAI_DEFAULT_PROVIDER', 'default').strip().lower() or 'default'
    if not re.fullmatch(r'[a-z0-9_-]{1,40}', default_provider):
        raise OpenAIConfigurationError('OPENAI_DEFAULT_PROVIDER содержит недопустимый идентификатор.')
    return [default_provider]


def get_settings(provider_id: str | None = None) -> OpenAISettings:
    """Читает настройки выбранного провайдера из окружения на каждый вызов."""
    ids = _provider_ids()
    selected_id = provider_id or os.getenv('OPENAI_DEFAULT_PROVIDER', ids[0]).strip().lower()
    if selected_id not in ids:
        raise OpenAIConfigurationError('Выбранный провайдер не настроен.')
    prefix = f'OPENAI_PROVIDER_{selected_id.upper().replace("-", "_")}_'
    legacy = selected_id == 'default' or len(ids) == 1 and not os.getenv('OPENAI_PROVIDERS')
    api_key = os.getenv(prefix + 'API_KEY', os.getenv('OPENAI_API_KEY', '') if legacy else '').strip()
    base_url = os.getenv(prefix + 'BASE_URL', os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1') if legacy else '').strip().rstrip('/')
    default_model = os.getenv(prefix + 'MODEL', os.getenv('OPENAI_MODEL', '') if legacy else '').strip()
    provider_name = os.getenv(prefix + 'NAME', '').strip()
    timeout_value = os.getenv('OPENAI_TIMEOUT_SECONDS', '60').strip()

    if not api_key:
        raise OpenAIConfigurationError('Не задан ключ API (OPENAI_API_KEY).')
    parsed_url = urlparse(base_url)
    if parsed_url.scheme != 'https' or not parsed_url.hostname or parsed_url.username or parsed_url.password:
        raise OpenAIConfigurationError('OPENAI_BASE_URL должен быть HTTPS-адресом API.')
    if not provider_name:
        provider_name = parsed_url.hostname or selected_id.replace('_', ' ').title()
    if not default_model or len(default_model) > 100:
        raise OpenAIConfigurationError('OPENAI_MODEL должен содержать от 1 до 100 символов.')
    try:
        timeout_seconds = float(timeout_value)
    except ValueError:
        raise OpenAIConfigurationError('OPENAI_TIMEOUT_SECONDS должен быть положительным числом.') from None
    if not 0 < timeout_seconds <= 600:
        raise OpenAIConfigurationError('OPENAI_TIMEOUT_SECONDS должен быть в диапазоне от 0 до 600.')

    return OpenAISettings(
        api_key=api_key,
        base_url=base_url,
        default_model=default_model,
        timeout_seconds=timeout_seconds,
        provider_id=selected_id,
        provider_name=provider_name or selected_id,
    )


def list_providers() -> list[dict[str, str]]:
    """Возвращает безопасные для UI сведения о настроенных провайдерах без ключей."""
    ids = _provider_ids()
    return [
        {
            'id': (settings := get_settings(provider_id)).provider_id,
            'name': settings.provider_name,
            'default_model': settings.default_model,
        }
        for provider_id in ids
    ]
