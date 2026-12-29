"""Проектный сценарий «Вставка описания» для сайта gnkmed.ru."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import (
    GNKMED_AUTHORIZATION_PAGE,
    GNKMED_LOGIN,
    GNKMED_PASSWORD,
    SITE_CONFIGS,
)
from scenarios.product_description_insert import run_product_description_insert

GNKMED_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['gnkmed']


def run_gnkmed_product_description_insert(
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> dict[str, int | str]:
    """Запускает вставку описаний с профилем gnkmed.ru."""
    print(
        '[GNKMED_PRODUCT_DESCRIPTION_INSERT][START][SUCCESS] '
        'Запуск вставки описаний gnkmed.ru.',
        flush=True,
    )
    result = run_product_description_insert(
        site_config=GNKMED_SITE_CONFIG,
        credentials={
            'authorization_page': GNKMED_AUTHORIZATION_PAGE,
            'login': GNKMED_LOGIN,
            'password': GNKMED_PASSWORD,
        },
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[GNKMED_PRODUCT_DESCRIPTION_INSERT][SUCCESS] Обработано: '
        f'{result["processed_count"]}; ошибок: {result["error_count"]}.',
        flush=True,
    )
    return result
