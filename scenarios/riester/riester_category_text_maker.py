"""Проектный сценарий заполнения основного текста для сайта riester.su.

Сценарий не содержит собственной бизнес-логики: он получает идентификаторы
сайта из ``config/config.py`` и запускает универсальный движок
``scenarios.category_text_maker.run_category_text_maker``. В дальнейшем здесь
появятся проектные особенности, отличающие riester от других сайтов.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.category_text_maker import CategoryTextResult, run_category_text_maker

RIESTER_CATEGORY_TEXT_SITE_CONFIG: Mapping[str, str] = SITE_CONFIGS['riester']


def run_riester_category_text_maker(
    category_url: str,
    key_phrase: str,
    *,
    search_engine: str = 'yandex',
    location_code: int,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    provider_id: str | None = None,
    completion: CompletionOptions | None = None,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> CategoryTextResult:
    """Запускает универсальный сценарий основного текста с профилем riester.su."""
    print('[RIESTER_CATEGORY_TEXT_MAKER][START][SUCCESS] Запуск проектного сценария riester.su.', flush=True)
    result = run_category_text_maker(
        category_url,
        key_phrase,
        search_engine=search_engine,
        location_code=location_code,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        provider_id=provider_id,
        completion=completion,
        site_config=RIESTER_CATEGORY_TEXT_SITE_CONFIG,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_CATEGORY_TEXT_MAKER][SUCCESS] Сценарий завершён; '
        f'текст: {len(result.answer)} символов.', flush=True,
    )
    return result
