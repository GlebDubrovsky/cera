"""Проектный сценарий «Отбор важных слов» для сайта lorshop.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_words_selection import (
    ProductWordsSelectionResult,
    run_product_words_selection,
)

LORSHOP_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['lorshop']


def run_lorshop_product_words_selection(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductWordsSelectionResult:
    """Запускает отбор важных слов с профилем lorshop.ru."""
    print(
        '[LORSHOP_PRODUCT_WORDS_SELECTION][START][SUCCESS] Запуск отбора слов lorshop.ru.',
        flush=True,
    )
    result = run_product_words_selection(
        site_config=LORSHOP_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[LORSHOP_PRODUCT_WORDS_SELECTION][SUCCESS] Сохранено: {result.saved}; '
        f'ошибок: {result.failed}.', flush=True,
    )
    return result
