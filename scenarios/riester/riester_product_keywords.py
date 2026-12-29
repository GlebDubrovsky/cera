"""Проектный сценарий «Ключевая фраза» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_keywords import ProductKeywordsResult, run_product_keywords

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_keywords(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductKeywordsResult:
    """Запускает генерацию ключевых фраз с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_KEYWORDS][START][SUCCESS] Запуск генерации ключевых '
        'фраз riester.su.', flush=True,
    )
    result = run_product_keywords(
        site_config=RIESTER_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_KEYWORDS][SUCCESS] Записано фраз: {result.saved}; '
        f'с ошибками: {result.failed}.', flush=True,
    )
    return result
