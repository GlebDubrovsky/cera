"""Проектный сценарий «Менеджер ссылок» для сайта riester.su.

Сценарий не содержит собственной бизнес-логики: он получает идентификаторы
сайта (база, таблицы, число слэшей) из ``config/config.py`` и запускает
универсальный движок ``scenarios.link_manager.run_link_manager``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from scenarios.link_manager import LinkManagerResult, run_link_manager

RIESTER_LINK_MANAGER_SITE_CONFIG: Mapping[str, str] = SITE_CONFIGS['riester']


def run_riester_link_manager(
    urls: list[str],
    action: str,
    *,
    worker_count: int = 5,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> LinkManagerResult:
    """Запускает универсальный менеджер ссылок с профилем riester.su."""
    print('[RIESTER_LINK_MANAGER][START][SUCCESS] Запуск проектного сценария riester.su.', flush=True)
    result = run_link_manager(
        urls,
        action,
        site_config=RIESTER_LINK_MANAGER_SITE_CONFIG,
        worker_count=worker_count,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_LINK_MANAGER][SUCCESS] Сценарий завершён; действие: {result.action}.',
        flush=True,
    )
    return result
