"""Проектный сценарий «Отбор важных слов» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_words_selection import (
    ProductWordsSelectionResult,
    run_product_words_selection,
)

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_words_selection(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductWordsSelectionResult:
    """Запускает отбор важных слов с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_WORDS_SELECTION][START][SUCCESS] Запуск отбора слов riester.su.',
        flush=True,
    )
    result = run_product_words_selection(
        site_config=RIESTER_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_WORDS_SELECTION][SUCCESS] Сохранено: {result.saved}; '
        f'ошибок: {result.failed}.', flush=True,
    )
    return result
