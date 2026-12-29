"""Проектный сценарий «Генерация описания» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_description import (
    ProductDescriptionResult,
    run_product_description,
)

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_description(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductDescriptionResult:
    """Запускает генерацию описаний с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_DESCRIPTION][START][SUCCESS] Запуск генерации описаний riester.su.',
        flush=True,
    )
    result = run_product_description(
        site_config=RIESTER_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_DESCRIPTION][SUCCESS] Сохранено: {result.saved}; '
        f'ошибок: {result.failed}.', flush=True,
    )
    return result
