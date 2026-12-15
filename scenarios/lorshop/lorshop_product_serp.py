"""Проектный сценарий «Поиск SERP» для сайта lorshop.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_serp import ProductSerpResult, run_product_serp

LORSHOP_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['lorshop']


def run_lorshop_product_serp(
    worker_count: int = 5,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductSerpResult:
    """Запускает сбор SERP с профилем lorshop.ru."""
    print('[LORSHOP_PRODUCT_SERP][START][SUCCESS] Запуск сбора SERP lorshop.ru.', flush=True)
    result = run_product_serp(
        site_config=LORSHOP_SITE_CONFIG,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[LORSHOP_PRODUCT_SERP][SUCCESS] Обработано: {result.processed}; '
        f'сохранено: {result.saved}.', flush=True,
    )
    return result
