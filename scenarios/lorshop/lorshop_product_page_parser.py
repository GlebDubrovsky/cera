"""Проектный сценарий «Получение данных со страницы» для сайта lorshop.ru.

Сценарий не содержит собственной бизнес-логики: он получает идентификаторы
сайта (база, таблица товаров и селекторы) из ``config/config.py`` и запускает
универсальный движок ``scenarios.product_page_parser.run_product_page_parser``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.product_page_parser import (
    ProductPageParserResult,
    run_product_page_parser,
)

LORSHOP_PRODUCT_PAGE_PARSER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['lorshop']


def run_lorshop_product_page_parser(
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductPageParserResult:
    """Запускает сбор данных со страниц товаров с профилем lorshop.ru."""
    print(
        '[LORSHOP_PRODUCT_PAGE_PARSER][START][SUCCESS] Запуск проектного сбора '
        'данных lorshop.ru.', flush=True,
    )
    result = run_product_page_parser(
        site_config=LORSHOP_PRODUCT_PAGE_PARSER_SITE_CONFIG,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[LORSHOP_PRODUCT_PAGE_PARSER][SUCCESS] Обработано: {result.processed}; '
        f'сохранено: {result.saved}; с ошибками: {result.failed}.', flush=True,
    )
    return result
