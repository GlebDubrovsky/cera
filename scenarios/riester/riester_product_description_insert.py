"""Проектный сценарий «Вставка описания» для сайта riester.su."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import (
    RIESTER_AUTHORIZATION_PAGE,
    RIESTER_LOGIN,
    RIESTER_PASSWORD,
    SITE_CONFIGS,
)
from scenarios.product_description_insert import run_product_description_insert

RIESTER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_product_description_insert(
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> dict[str, int | str]:
    """Запускает вставку описаний с профилем riester.su."""
    print(
        '[RIESTER_PRODUCT_DESCRIPTION_INSERT][START][SUCCESS] '
        'Запуск вставки описаний riester.su.',
        flush=True,
    )
    result = run_product_description_insert(
        site_config=RIESTER_SITE_CONFIG,
        credentials={
            'authorization_page': RIESTER_AUTHORIZATION_PAGE,
            'login': RIESTER_LOGIN,
            'password': RIESTER_PASSWORD,
        },
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_DESCRIPTION_INSERT][SUCCESS] Обработано: '
        f'{result["processed_count"]}; ошибок: {result["error_count"]}.',
        flush=True,
    )
    return result
