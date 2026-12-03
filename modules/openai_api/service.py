"""Клиент OpenAI-совместимого Chat Completions API, независимый от FastAPI."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from modules.openai_api.settings import OpenAIConfigurationError, get_settings

MAX_MESSAGES = 100
MAX_MESSAGE_LENGTH = 100_000
MAX_TOTAL_CONTENT_LENGTH = 200_000
MAX_IMAGE_URL_LENGTH = 10_000_000
_ALLOWED_ROLES = {'system', 'user', 'assistant', 'tool'}
_ALLOWED_CONTENT_BLOCKS = {'text', 'image_url'}


class OpenAIInputError(ValueError):
    """Входные данные не соответствуют контракту модуля."""


class OpenAIAPIError(RuntimeError):
    """Запрос к OpenAI-совместимому API завершился ошибкой или некорректным ответом."""


class OpenAITransientAPIError(OpenAIAPIError):
    """Временный сбой API с необязательной задержкой повтора от провайдера."""

    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


def _normalize_vision_blocks(content: object, index: int) -> tuple[list[dict[str, str]], int]:
    """Проверяет мультимодальное содержимое и возвращает блоки с длиной текста.

    Изображения передаются отдельными ``image_url``-блоками, поэтому их base64
    не входит в общий лимит текста, а ограничивается собственным пределом.
    """
    if not isinstance(content, list) or not content:
        raise OpenAIInputError(
            f'Содержимое сообщения {index} должно быть непустой строкой или списком блоков.'
        )

    normalized_blocks: list[dict[str, str]] = []
    text_length = 0
    for block_index, block in enumerate(content, start=1):
        if not isinstance(block, Mapping):
            raise OpenAIInputError(f'Блок {block_index} сообщения {index} должен быть объектом.')
        block_type = block.get('type')
        if block_type not in _ALLOWED_CONTENT_BLOCKS:
            raise OpenAIInputError(
                f'У блока {block_index} сообщения {index} недопустимый тип.'
            )
        if block_type == 'text':
            text = block.get('text')
            if not isinstance(text, str) or not text.strip():
                raise OpenAIInputError(
                    f'Текстовый блок {block_index} сообщения {index} должен быть непустой строкой.'
                )
            if len(text) > MAX_MESSAGE_LENGTH:
                raise OpenAIInputError(
                    f'Текстовый блок {block_index} сообщения {index} превышает допустимый размер.'
                )
            text_length += len(text)
            normalized_blocks.append({'type': 'text', 'text': text})
        else:
            image_url = block.get('image_url')
            if not isinstance(image_url, Mapping):
                raise OpenAIInputError(
                    f'Блок image_url {block_index} сообщения {index} должен содержать url.'
                )
            url = image_url.get('url')
            if not isinstance(url, str) or not url.strip():
                raise OpenAIInputError(
                    f'URL изображения в блоке {block_index} сообщения {index} не должен быть пустым.'
                )
            if len(url) > MAX_IMAGE_URL_LENGTH:
                raise OpenAIInputError(
                    f'Изображение в блоке {block_index} сообщения {index} превышает допустимый размер.'
                )
            normalized_blocks.append({'type': 'image_url', 'image_url': {'url': url}})
    return normalized_blocks, text_length


def _validate_messages(messages: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """Ограничивает форму и размер диалога до сетевого вызова и тарификации.

    ``content`` допускает обычный текст или список мультимодальных блоков
    ``text``/``image_url`` для vision-моделей; текстовый путь сохраняет
    прежний контракт без изменений.
    """
    if isinstance(messages, (str, bytes)) or not isinstance(messages, Sequence):
        raise OpenAIInputError('messages должен быть списком сообщений.')
    if not messages or len(messages) > MAX_MESSAGES:
        raise OpenAIInputError(f'Число сообщений должно быть от 1 до {MAX_MESSAGES}.')

    normalized: list[dict[str, object]] = []
    total_content_length = 0
    for index, message in enumerate(messages, start=1):
        if not isinstance(message, Mapping):
            raise OpenAIInputError(f'Сообщение {index} должно быть объектом с role и content.')
        role = message.get('role')
        content = message.get('content')
        if not isinstance(role, str) or role not in _ALLOWED_ROLES:
            raise OpenAIInputError(f'У сообщения {index} недопустимая роль.')
        if isinstance(content, list):
            normalized_content, content_length = _normalize_vision_blocks(content, index)
        else:
            if not isinstance(content, str) or not content.strip():
                raise OpenAIInputError(
                    f'Содержимое сообщения {index} должно быть непустой строкой или списком блоков.'
                )
            if len(content) > MAX_MESSAGE_LENGTH:
                raise OpenAIInputError(f'Сообщение {index} превышает допустимый размер.')
            normalized_content = content
            content_length = len(content)
        total_content_length += content_length
        if total_content_length > MAX_TOTAL_CONTENT_LENGTH:
            raise OpenAIInputError('Общий размер сообщений превышает допустимый предел.')
        normalized.append({'role': role, 'content': normalized_content})
    return normalized


def _validate_optional_parameters(
    model: str | None,
    temperature: float | None,
    max_tokens: int | None,
    top_p: float | None,
) -> None:
    if model is not None and (not isinstance(model, str) or not model.strip() or len(model) > 100):
        raise OpenAIInputError('model должен содержать от 1 до 100 символов.')
    if temperature is not None and (isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2):
        raise OpenAIInputError('temperature должна быть числом от 0 до 2.')
    if max_tokens is not None and (isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= 65536):
        raise OpenAIInputError('max_tokens должен быть целым числом от 1 до 65536.')
    if top_p is not None and (isinstance(top_p, bool) or not isinstance(top_p, (int, float)) or not 0 <= top_p <= 1):
        raise OpenAIInputError('top_p должна быть числом от 0 до 1.')


def chat_completion(
    messages: Sequence[Mapping[str, object]],
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    top_p: float | None = None,
    reasoning_enabled: bool | None = None,
    timeout_seconds: float | None = None,
    provider_id: str | None = None,
) -> dict[str, Any]:
    """Отправляет Chat Completions-запрос и возвращает JSON-ответ провайдера.

    ``reasoning_enabled`` управляет рассуждениями вызова: ``None`` сохраняет
    поведение модели, а ``True`` и ``False`` передаются в ``reasoning.enabled``.
    ``timeout_seconds`` переопределяет настроенный таймаут только для этого запроса.
    Поддержка явного управления зависит от модели и провайдера.
    """
    print('[OPENAI_API][VALIDATION][START] Проверка сообщений и параметров запроса.', flush=True)
    normalized_messages = _validate_messages(messages)
    _validate_optional_parameters(model, temperature, max_tokens, top_p)
    if reasoning_enabled is not None and not isinstance(reasoning_enabled, bool):
        raise OpenAIInputError('reasoning_enabled должен быть логическим значением или None.')
    if timeout_seconds is not None and (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not 0 < timeout_seconds <= 600
    ):
        raise OpenAIInputError('timeout_seconds должен быть числом от 0 до 600.')
    settings = get_settings(provider_id)
    request_timeout = settings.timeout_seconds if timeout_seconds is None else timeout_seconds

    payload: dict[str, object] = {
        'model': model.strip() if model else settings.default_model,
        'messages': normalized_messages,
        'stream': False,
    }
    if temperature is not None:
        payload['temperature'] = temperature
    if max_tokens is not None:
        payload['max_tokens'] = max_tokens
    if top_p is not None:
        payload['top_p'] = top_p
    if reasoning_enabled is not None:
        payload['reasoning'] = {'enabled': reasoning_enabled}

    print(f'[OPENAI_API][REQUEST][START] Отправка запроса ({len(normalized_messages)} сообщений).', flush=True)
    try:
        response = requests.post(
            f'{settings.base_url}/chat/completions',
            headers={
                'Authorization': f'Bearer {settings.api_key}',
                'Content-Type': 'application/json',
            },
            json=payload,
            timeout=request_timeout,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        print(f'[OPENAI_API][REQUEST][FAILURE] Сетевой запрос завершён ошибкой {type(error).__name__}.', flush=True)
        status_code = getattr(getattr(error, 'response', None), 'status_code', None)
        is_retryable_status = status_code in {408, 425, 429} or (
            isinstance(status_code, int) and 500 <= status_code <= 599
        )
        is_retryable_network_error = (
            isinstance(error, (requests.Timeout, requests.ConnectionError))
            and not isinstance(error, requests.SSLError)
        )
        retry_after_seconds = None
        if status_code == 429:
            response_headers = getattr(getattr(error, 'response', None), 'headers', {})
            retry_after = response_headers.get('Retry-After') if isinstance(response_headers, Mapping) else None
            if isinstance(retry_after, str):
                try:
                    retry_after_seconds = max(0.0, float(retry_after))
                except ValueError:
                    try:
                        retry_at = parsedate_to_datetime(retry_after)
                        if retry_at.tzinfo is None:
                            retry_at = retry_at.replace(tzinfo=timezone.utc)
                        retry_after_seconds = max(
                            0.0,
                            (retry_at - datetime.now(timezone.utc)).total_seconds(),
                        )
                    except (TypeError, ValueError, OverflowError):
                        retry_after_seconds = None
        if is_retryable_network_error or is_retryable_status:
            raise OpenAITransientAPIError(
                'Не удалось получить ответ от OpenAI-совместимого API.',
                retry_after_seconds=retry_after_seconds,
            ) from None
        raise OpenAIAPIError('Не удалось получить ответ от OpenAI-совместимого API.') from None

    try:
        result = response.json()
    except ValueError:
        print('[OPENAI_API][RESPONSE][FAILURE] API вернул некорректный JSON.', flush=True)
        raise OpenAIAPIError('API вернул ответ в неизвестном формате.') from None
    if not isinstance(result, dict) or not isinstance(result.get('choices'), list) or not result['choices']:
        print('[OPENAI_API][RESPONSE][FAILURE] В ответе отсутствует список choices.', flush=True)
        raise OpenAIAPIError('API вернул ответ без вариантов completion.')

    print('[OPENAI_API][RESPONSE][SUCCESS] Получен ответ API.', flush=True)
    return result


def list_models(provider_id: str | None = None) -> list[dict[str, str]]:
    """Получает список моделей выбранного провайдера, не раскрывая его ключ."""
    settings = get_settings(provider_id)
    try:
        response = requests.get(
            f'{settings.base_url}/models',
            headers={'Authorization': f'Bearer {settings.api_key}'},
            timeout=settings.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise OpenAIAPIError('Не удалось получить список моделей провайдера.') from None
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise OpenAIAPIError('Провайдер вернул список моделей в неизвестном формате.')
    models = [
        {'id': item['id'], 'name': item.get('name', item['id'])}
        for item in data
        if isinstance(item, dict) and isinstance(item.get('id'), str) and item['id'].strip()
        and item.get('type', 'chat') == 'chat'
    ]
    return sorted(models, key=lambda model: model['id'].casefold())
