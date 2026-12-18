"""Проектный сценарий «Ключевая фраза» для сайта lorshop.ru.

Сценарий не содержит собственной бизнес-логики: он получает идентификаторы
сайта (база и таблица товаров) из ``config/config.py`` и запускает
универсальный движок ``scenarios.product_keywords.run_product_keywords``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_keywords import ProductKeywordsResult, run_product_keywords

LORSHOP_PRODUCT_KEYWORDS_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['lorshop']


def run_lorshop_product_keywords(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductKeywordsResult:
    """Запускает генерацию ключевых фраз с профилем lorshop.ru."""
    print(
        '[LORSHOP_PRODUCT_KEYWORDS][START][SUCCESS] Запуск генерации ключевых '
        'фраз lorshop.ru.', flush=True,
    )
    result = run_product_keywords(
        site_config=LORSHOP_PRODUCT_KEYWORDS_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[LORSHOP_PRODUCT_KEYWORDS][SUCCESS] Записано фраз: {result.saved}; '
        f'с ошибками: {result.failed}.', flush=True,
    )
    return result
