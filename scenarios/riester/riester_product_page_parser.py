"""Проектный сценарий «Получение данных со страницы» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_page_parser import (
    ProductPageParserResult,
    run_product_page_parser,
)

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_page_parser(
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductPageParserResult:
    """Запускает сбор данных со страниц товаров с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_PAGE_PARSER][START][SUCCESS] Запуск проектного сбора '
        'данных riester.su.', flush=True,
    )
    result = run_product_page_parser(
        site_config=RIESTER_SITE_CONFIG,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_PAGE_PARSER][SUCCESS] Обработано: {result.processed}; '
        f'сохранено: {result.saved}; с ошибками: {result.failed}.', flush=True,
    )
    return result
