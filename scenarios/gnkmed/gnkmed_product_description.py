"""Проектный сценарий «Генерация описания» для сайта gnkmed.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_description import (
    ProductDescriptionResult,
    run_product_description,
)

GNKMED_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['gnkmed']


def run_gnkmed_product_description(
    *,
    completion: CompletionOptions | None = None,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductDescriptionResult:
    """Запускает генерацию описаний с профилем gnkmed.ru."""
    print(
        '[GNKMED_PRODUCT_DESCRIPTION][START][SUCCESS] Запуск генерации описаний gnkmed.ru.',
        flush=True,
    )
    result = run_product_description(
        site_config=GNKMED_SITE_CONFIG,
        completion=completion,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[GNKMED_PRODUCT_DESCRIPTION][SUCCESS] Сохранено: {result.saved}; '
        f'ошибок: {result.failed}.', flush=True,
    )
    return result
