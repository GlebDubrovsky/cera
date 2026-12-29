"""Повторные вызовы Chat Completions с проверкой предметного ответа."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from threading import Event
from typing import Any, TypeVar

from modules.openai_api.service import (
    OpenAIAPIError,
    OpenAIInputError,
    OpenAITransientAPIError,
    chat_completion,
)
from modules.openai_api.settings import OpenAIConfigurationError

T = TypeVar('T')


class OpenAIRequestCancelledError(RuntimeError):
    """Запрос остановлен между отдельными попытками обращения к API."""


def _extract_message_text(message: Any) -> str:
    """Достаёт текст ответа из ``message``, поддерживая разные формы ``content``.

    Провайдеры могут вернуть ``content`` как строку (стандарт OpenAI), как
    список блоков ``{type: 'text', text: ...}`` (Anthropic-стиль) или положить
    финальный текст в ``reasoning_content`` для reasoning-моделей. Возвращает
    пустую строку, если ни одна из форм не дала текста.
    """
    if not isinstance(message, Mapping):
        return ''
    content = message.get('content')
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts = [
            block['text'].strip()
            for block in content
            if isinstance(block, Mapping) and block.get('type') == 'text'
            and isinstance(block.get('text'), str) and block['text'].strip()
        ]
        if parts:
            return ' '.join(parts).strip()
    reasoning = message.get('reasoning_content')
    if isinstance(reasoning, str) and reasoning.strip():
        return reasoning.strip()
    return ''


def chat_completion_with_retries(
    messages: Sequence[Mapping[str, object]],
    *,
    response_validator: Callable[[str], T] | None = None,
    completion_runner: Callable[..., Mapping[str, Any]] = chat_completion,
    max_attempts: int = 3,
    initial_delay_seconds: float = 2,
    max_delay_seconds: float = 8,
    total_timeout_seconds: float = 600,
    stop_event: Event | None = None,
    **completion_options: Any,
) -> T | str:
    """Запрашивает completion и повторяет временные сбои или отклонённый ответ.

    Валидатор преобразует текст ответа в результат либо выбрасывает ``ValueError``
    при нарушении предметного формата. Повторные вызовы делят общий временной
    бюджет, ограничивающий ожидание при медленных ответах. Постоянные ошибки
    конфигурации, входных данных и API не повторяются.
    """
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
        raise ValueError('max_attempts должен быть целым числом от 1 до 10.')
    if (isinstance(initial_delay_seconds, bool) or not isinstance(initial_delay_seconds, (int, float))
            or initial_delay_seconds < 0):
        raise ValueError('initial_delay_seconds должен быть неотрицательным числом.')
    if (isinstance(max_delay_seconds, bool) or not isinstance(max_delay_seconds, (int, float))
            or max_delay_seconds < initial_delay_seconds):
        raise ValueError('max_delay_seconds должен быть не меньше начальной задержки.')
    if (isinstance(total_timeout_seconds, bool)
            or not isinstance(total_timeout_seconds, (int, float))
            or not 0 < total_timeout_seconds <= 3600):
        raise ValueError('total_timeout_seconds должен быть числом от 0 до 3600.')

    last_error: Exception | None = None
    started_at = time.monotonic()
    attempt_count = 0
    for attempt in range(1, max_attempts + 1):
        if stop_event is not None and stop_event.is_set():
            raise OpenAIRequestCancelledError('Запрос к модели остановлен.')
        remaining_seconds = float(total_timeout_seconds) - (time.monotonic() - started_at)
        if remaining_seconds <= 0:
            break
        attempt_count = attempt
        print(
            f'[OPENAI_RETRY][ATTEMPT][START] Попытка {attempt}/{max_attempts}.',
            flush=True,
        )
        try:
            attempt_options = dict(completion_options)
            requested_timeout = attempt_options.get('timeout_seconds', remaining_seconds)
            attempt_options['timeout_seconds'] = min(
                float(requested_timeout), remaining_seconds, 600.0,
            )
            response = completion_runner(messages, **attempt_options)
            choices = response.get('choices')
            message = choices[0].get('message') if isinstance(choices, list) and choices else None
            content = _extract_message_text(message)
            if not content:
                raise ValueError('Модель вернула пустой или некорректный текстовый ответ.')
            result = response_validator(content) if response_validator else content
            print(
                f'[OPENAI_RETRY][ATTEMPT][SUCCESS] Попытка {attempt}/{max_attempts}.',
                flush=True,
            )
            return result
        except OpenAITransientAPIError as error:
            last_error = error
            provider_delay_seconds = error.retry_after_seconds
        except (OpenAIAPIError, OpenAIConfigurationError, OpenAIInputError):
            raise
        except ValueError as error:
            last_error = error
            provider_delay_seconds = None

        if attempt == max_attempts:
            break
        delay_seconds = min(
            max(
                float(initial_delay_seconds) * (2 ** (attempt - 1)),
                float(provider_delay_seconds or 0),
            ),
            float(max_delay_seconds) if provider_delay_seconds is None else float('inf'),
        )
        remaining_seconds = float(total_timeout_seconds) - (time.monotonic() - started_at)
        if remaining_seconds <= 0:
            break
        delay_seconds = min(delay_seconds, remaining_seconds)
        print(
            f'[OPENAI_RETRY][ATTEMPT][RETRY] Ошибка {type(last_error).__name__}; '
            f'следующая попытка через {delay_seconds:g} сек.',
            flush=True,
        )
        if delay_seconds:
            if stop_event is not None:
                if stop_event.wait(delay_seconds):
                    raise OpenAIRequestCancelledError('Запрос к модели остановлен.')
            else:
                time.sleep(delay_seconds)

    print(
        f'[OPENAI_RETRY][REQUEST][FAILURE] Выполнено попыток: {attempt_count}/{max_attempts}; '
        f'ошибка {type(last_error).__name__ if last_error else "UnknownError"}.',
        flush=True,
    )
    if last_error is None:
        raise TimeoutError('Бюджет времени запроса модели исчерпан.')
    raise last_error


__all__ = ['OpenAIRequestCancelledError', 'chat_completion_with_retries']
