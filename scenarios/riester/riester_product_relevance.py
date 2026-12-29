"""Проектный сценарий «Стартовая релевантность» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_relevance import ProductRelevanceResult, run_product_relevance

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_relevance(
    worker_count: int = 5,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductRelevanceResult:
    """Запускает расчёт релевантности с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_RELEVANCE][START][SUCCESS] Запуск релевантности riester.su.',
        flush=True,
    )
    result = run_product_relevance(
        site_config=RIESTER_SITE_CONFIG,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_RELEVANCE][SUCCESS] Сохранено: {result.saved}; '
        f'важных слов: {result.words_found}.', flush=True,
    )
    return result
