"""Проектный сценарий «Стартовая релевантность» для сайта gnkmed.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_relevance import ProductRelevanceResult, run_product_relevance

GNKMED_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['gnkmed']


def run_gnkmed_product_relevance(
    worker_count: int = 5,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductRelevanceResult:
    """Запускает расчёт релевантности с профилем gnkmed.ru."""
    print(
        '[GNKMED_PRODUCT_RELEVANCE][START][SUCCESS] Запуск релевантности gnkmed.ru.',
        flush=True,
    )
    result = run_product_relevance(
        site_config=GNKMED_SITE_CONFIG,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[GNKMED_PRODUCT_RELEVANCE][SUCCESS] Сохранено: {result.saved}; '
        f'важных слов: {result.words_found}.', flush=True,
    )
    return result
