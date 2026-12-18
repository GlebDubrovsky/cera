"""Единый носитель настроек вызова нейросети и пресеты по задачам.

Сценарии с нейросетью получают готовый :class:`CompletionOptions` (из UI или
пресет по умолчанию) и вызывают ``options.run(messages, ...)``. Сам объект
инкапсулирует и параметры генерации (провайдер, модель, температура, токены),
и параметры повторов/ожидания (число попыток, задержки, общий бюджет времени),
поэтому ни сценарию, ни роутеру не нужно собирать десяток отдельных аргументов.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from threading import Event
from typing import Any, TypeVar

from modules.openai_api.retry import chat_completion_with_retries

T = TypeVar('T')


@dataclass(frozen=True)
class CompletionOptions:
    """Настройки одного вызова нейросети с повторами.

    Параметры генерации передаются в ``chat_completion`` как есть; параметры
    повторов — в ``chat_completion_with_retries``. Значение ``None`` означает
    «взять значение по умолчанию провайдера/модели», поэтому ``None`` не
    перетирает пресет при слиянии через :meth:`merged`.
    """

    provider_id: str | None = None
    model: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None
    reasoning_enabled: bool | None = None
    max_attempts: int = 3
    initial_delay_seconds: float = 2
    max_delay_seconds: float = 8
    total_timeout_seconds: float = 600
    timeout_seconds: float | None = 300

    def __post_init__(self) -> None:
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) or not 1 <= self.max_attempts <= 10:
            raise ValueError('max_attempts должен быть целым числом от 1 до 10.')
        if (isinstance(self.initial_delay_seconds, bool)
                or not isinstance(self.initial_delay_seconds, (int, float))
                or self.initial_delay_seconds < 0):
            raise ValueError('initial_delay_seconds должен быть неотрицательным числом.')
        if (isinstance(self.max_delay_seconds, bool)
                or not isinstance(self.max_delay_seconds, (int, float))
                or self.max_delay_seconds < self.initial_delay_seconds):
            raise ValueError('max_delay_seconds должен быть не меньше initial_delay_seconds.')
        if (isinstance(self.total_timeout_seconds, bool)
                or not isinstance(self.total_timeout_seconds, (int, float))
                or not 0 < self.total_timeout_seconds <= 3600):
            raise ValueError('total_timeout_seconds должен быть числом от 0 до 3600.')
        if self.timeout_seconds is not None and (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not 0 < self.timeout_seconds <= 600
        ):
            raise ValueError('timeout_seconds должен быть числом от 0 до 600.')
        if self.temperature is not None and (
            isinstance(self.temperature, bool)
            or not isinstance(self.temperature, (int, float))
            or not 0 <= self.temperature <= 2
        ):
            raise ValueError('temperature должна быть числом от 0 до 2.')
        if self.max_tokens is not None and (
            isinstance(self.max_tokens, bool)
            or not isinstance(self.max_tokens, int)
            or not 1 <= self.max_tokens <= 65536
        ):
            raise ValueError('max_tokens должен быть целым числом от 1 до 65536.')
        if self.top_p is not None and (
            isinstance(self.top_p, bool)
            or not isinstance(self.top_p, (int, float))
            or not 0 <= self.top_p <= 1
        ):
            raise ValueError('top_p должна быть числом от 0 до 1.')
        if self.model is not None and (not isinstance(self.model, str) or not self.model.strip() or len(self.model) > 100):
            raise ValueError('model должен содержать от 1 до 100 символов.')

    def run(
        self,
        messages: Sequence[Mapping[str, object]],
        *,
        response_validator: Callable[[str], T] | None = None,
        stop_event: Event | None = None,
        completion_runner: Callable[..., Mapping[str, Any]] | None = None,
    ) -> T | str:
        """Вызывает модель с заданными настройками и повторами временных сбоев.

        Возвращает результат валидатора, если он передан, иначе текст ответа.
        """
        kwargs: dict[str, Any] = {}
        if completion_runner is not None:
            kwargs['completion_runner'] = completion_runner
        return chat_completion_with_retries(
            messages,
            response_validator=response_validator,
            max_attempts=self.max_attempts,
            initial_delay_seconds=self.initial_delay_seconds,
            max_delay_seconds=self.max_delay_seconds,
            total_timeout_seconds=self.total_timeout_seconds,
            stop_event=stop_event,
            provider_id=self.provider_id,
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            top_p=self.top_p,
            reasoning_enabled=self.reasoning_enabled,
            timeout_seconds=self.timeout_seconds,
            **kwargs,
        )

    def merged(self, **overrides: Any) -> 'CompletionOptions':
        """Возвращает копию, применяя только не-``None`` переопределения.

        Удобно для наложения значений формы на пресет: пустые поля UI (``None``)
        не затирают дефолты пресета.
        """
        changes = {key: value for key, value in overrides.items() if value is not None}
        return dataclasses.replace(self, **changes)


def get_completion_preset(name: str) -> CompletionOptions:
    """Возвращает пресет настроек нейросети по имени задачи.

    Пресеты хранят значения по умолчанию (провайдер, модель, температура,
    токены и ожидание) для каждого сценария с нейросетью. Значения провайдера
    и модели при необходимости переопределяются переменными окружения.
    """
    preset = COMPLETION_PRESETS.get(name)
    if preset is None:
        raise ValueError(f'Неизвестный пресет нейросети: {name}.')
    return preset


def completion_from_parts(
    preset_name: str,
    *,
    provider_model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    max_attempts: int | None = None,
    timeout_seconds: float | None = None,
) -> CompletionOptions:
    """Собирает :class:`CompletionOptions` из полей формы поверх пресета.

    ``provider_model`` ожидается в формате ``provider_id|model``; пустые поля
    формы (``None``) не перетирают значения пресета.
    """
    provider_id: str | None = None
    model: str | None = None
    if provider_model:
        provider_id, separator, model = provider_model.partition('|')
        if not separator or not provider_id or not model:
            raise ValueError('Выбери поставщика и модель OpenAI API.')
    return get_completion_preset(preset_name).merged(
        provider_id=provider_id,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        max_attempts=max_attempts,
        timeout_seconds=timeout_seconds,
    )


def _env_or(value: str | None, default: str | None) -> str | None:
    """Читает непустую переменную окружения или возвращает запасное значение."""
    if value is None:
        return default
    return value.strip() or default


COMPLETION_PRESETS: dict[str, CompletionOptions] = {
    'product_anons_maker': CompletionOptions(),
    'category_text_maker': CompletionOptions(),
    'canvas_structure': CompletionOptions(
        provider_id=_env_or(os.getenv('CANVAS_VISION_PROVIDER'), 'claude'),
        model=_env_or(os.getenv('CANVAS_VISION_MODEL'), None),
        temperature=0.1,
        max_tokens=2000,
    ),
    'auto_news_meta_tags': CompletionOptions(),
    'product_keywords': CompletionOptions(
        provider_id=_env_or(os.getenv('PRODUCT_KEYWORDS_PROVIDER'), 'deepseek'),
        model=_env_or(os.getenv('PRODUCT_KEYWORDS_MODEL'), 'deepseek-v4.1-flash'),
        temperature=0.3,
        max_tokens=30000,
    ),
    'product_words_selection': CompletionOptions(
        provider_id=_env_or(os.getenv('WORDS_SELECTION_PROVIDER'), 'deepseek'),
        model=_env_or(os.getenv('WORDS_SELECTION_MODEL'), 'deepseek-v4.1-flash'),
        temperature=0.1,
        max_tokens=32000,
    ),
    'product_description': CompletionOptions(
        provider_id=_env_or(os.getenv('PRODUCT_DESCRIPTION_PROVIDER'), 'deepseek'),
        model=_env_or(os.getenv('PRODUCT_DESCRIPTION_MODEL'), 'deepseek-v4.1-flash'),
        temperature=0.1,
        max_tokens=32000,
    ),
}


__all__ = ['CompletionOptions', 'get_completion_preset', 'COMPLETION_PRESETS']
