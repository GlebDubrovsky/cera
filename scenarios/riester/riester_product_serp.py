"""Проектный сценарий «Поиск SERP» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_serp import ProductSerpResult, run_product_serp

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_serp(
    worker_count: int = 5,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductSerpResult:
    """Запускает сбор SERP с профилем riester.su."""
    print('[RIESTER_PRODUCT_SERP][START][SUCCESS] Запуск сбора SERP riester.su.', flush=True)
    result = run_product_serp(
        site_config=RIESTER_SITE_CONFIG,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_SERP][SUCCESS] Обработано: {result.processed}; '
        f'сохранено: {result.saved}.', flush=True,
    )
    return result
