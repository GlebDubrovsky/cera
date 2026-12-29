"""Проектный сценарий «Вставка описания» для сайта lorshop.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import (
    LORSHOP_AUTHORIZATION_PAGE,
    LORSHOP_LOGIN,
    LORSHOP_PASSWORD,
    SITE_CONFIGS,
)
from scenarios.product_description_insert import run_product_description_insert

LORSHOP_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['lorshop']


def run_lorshop_product_description_insert(
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> dict[str, int | str]:
    """Запускает вставку описаний с профилем lorshop.ru."""
    print(
        '[LORSHOP_PRODUCT_DESCRIPTION_INSERT][START][SUCCESS] '
        'Запуск вставки описаний lorshop.ru.',
        flush=True,
    )
    result = run_product_description_insert(
        site_config=LORSHOP_SITE_CONFIG,
        credentials={
            'authorization_page': LORSHOP_AUTHORIZATION_PAGE,
            'login': LORSHOP_LOGIN,
            'password': LORSHOP_PASSWORD,
        },
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[LORSHOP_PRODUCT_DESCRIPTION_INSERT][SUCCESS] Обработано: '
        f'{result["processed_count"]}; ошибок: {result["error_count"]}.',
        flush=True,
    )
    return result


__all__ = ['run_lorshop_product_description_insert']
