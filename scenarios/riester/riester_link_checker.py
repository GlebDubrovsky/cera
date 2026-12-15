"""Проектный сценарий «Проверка ссылок» для сайта riester.su.

Сценарий не содержит собственной бизнес-логики: он получает идентификаторы
сайта (база и таблицы) из ``config/config.py`` и запускает универсальный
движок ``scenarios.link_checker.run_link_checker``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.link_checker import LinkCheckerResult, run_link_checker

RIESTER_LINK_CHECKER_SITE_CONFIG: Mapping[str, object] = SITE_CONFIGS['riester']


def run_riester_link_checker(
    *,
    scope: str = 'all',
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> LinkCheckerResult:
    """Запускает универсальную проверку ссылок с профилем riester.su."""
    print('[RIESTER_LINK_CHECKER][START][SUCCESS] Запуск проектной проверки riester.su.', flush=True)
    result = run_link_checker(
        site_config=RIESTER_LINK_CHECKER_SITE_CONFIG,
        scope=scope,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_LINK_CHECKER][SUCCESS] Проверено: {result.total}; '
        f'битых: {result.broken}.', flush=True,
    )
    return result
