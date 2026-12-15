"""Универсальный сценарий «Проверка ссылок».

Читает ссылки из таблиц категорий и товаров базы сайта, проверяет каждую на
работоспособность (пять попыток с растущим интервалом) и записывает результат
в столбец ``status_url``: фактический HTTP-код для доступных ссылок и 0 для
недоступных. Ссылки из базы не удаляются.

Движок не привязан к конкретному сайту: профиль передаётся через
``site_config``, где указаны имя базы и таблицы хранения ссылок.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from modules.site_tools.url_status_checker import get_url_status
from shared.parallel_tasks import iter_parallel_tasks
from shared.site_db import fetch_table_urls, site_database_engine, update_url_status

MIN_ITERATION_DELAY_SECONDS = 2
CHECK_ATTEMPTS = 5
CHECK_PAUSE_SECONDS = 2
CHECK_BACKOFF_MULTIPLIER = 2
DEFAULT_WORKER_COUNT = 5
MAX_WORKER_COUNT = 10


class LinkCheckerStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class LinkCheckerResult:
    """Сводка проверки ссылок сайта."""

    total: int
    working: int
    broken: int
    categories_broken: int
    products_broken: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[LINK_CHECKER][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise LinkCheckerStopped('Проверка ссылок остановлена.')


def _check_entry_status(entry: tuple[str, str]) -> int:
    """Возвращает HTTP-код URL или 0 при недоступности (вызывается в воркере).

    Пять попыток с растущим интервалом выполняются внутри ``get_url_status``,
    поэтому воркер целиком сетевой и не трогает базу данных.
    """
    _table, url = entry
    return get_url_status(
        url,
        attempts=CHECK_ATTEMPTS,
        pause_seconds=CHECK_PAUSE_SECONDS,
        backoff_multiplier=CHECK_BACKOFF_MULTIPLIER,
    )


def run_link_checker(
    site_config: Mapping[str, object] | None = None,
    *,
    scope: str = 'all',
    worker_count: int = DEFAULT_WORKER_COUNT,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> LinkCheckerResult:
    """Проверяет ссылки сайта и обновляет их статус ``status_url`` в таблицах.

    ``scope`` выбирает проверяемые таблицы: ``'all'`` (по умолчанию),
    ``'categories'`` или ``'products'``. Сетевая проверка выполняется
    параллельно в ``worker_count`` потоков, а запись статусов в базу идёт
    последовательно в управляющем потоке. Публичный entry point, доступный
    и из кода, и через HTTP-адаптер.
    """
    print('[LINK_CHECKER][START][SUCCESS] Запуск проверки ссылок.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if site_config is None:
        raise ValueError('Для проверки ссылок требуется конфигурация сайта.')
    domain = str(site_config.get('domain', ''))
    categories_table = str(site_config.get('categories_table', 'categories'))
    products_table = str(site_config.get('products_table', 'products'))
    scope = (scope or 'all').strip().lower()
    if scope not in {'all', 'categories', 'products'}:
        raise ValueError(
            f'Недопустимый scope проверки ссылок: {scope!r}. '
            'Допустимые значения: all, categories, products.'
        )
    if isinstance(worker_count, bool) or not isinstance(worker_count, int) or not 1 <= worker_count <= MAX_WORKER_COUNT:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKER_COUNT}.')
    print(
        f'[LINK_CHECKER][CONFIG][SUCCESS] Профиль {domain}; scope={scope}; '
        f'потоков: {worker_count}; таблицы: {categories_table}, {products_table}.',
        flush=True,
    )

    engine = site_database_engine(site_config, 'LINK_CHECKER')
    counts = {
        'working': 0, 'broken': 0,
        'categories_broken': 0, 'products_broken': 0,
    }
    try:
        with engine.connect() as connection:
            category_urls = (
                fetch_table_urls(connection, categories_table)
                if scope in {'all', 'categories'} else []
            )
            product_urls = (
                fetch_table_urls(connection, products_table)
                if scope in {'all', 'products'} else []
            )

        entries = [(categories_table, url) for url in category_urls] + \
                  [(products_table, url) for url in product_urls]
        total = len(entries)
        print(
            f'[LINK_CHECKER][TOTAL][INFO] Ссылок к проверке: {total} '
            f'(категорий: {len(category_urls)}, товаров: {len(product_urls)}).',
            flush=True,
        )

        processed = 0
        for result in iter_parallel_tasks(
            entries,
            worker_count,
            _check_entry_status,
            stop_event=stop_event,
            worker_delay_seconds=MIN_ITERATION_DELAY_SECONDS,
            thread_name_prefix='link-checker-check',
        ):
            _check_stop(stop_event, 'ITEM')
            table, url = result.item
            processed += 1
            status = 0 if result.error is not None else (result.value or 0)
            if status == 200:
                counts['working'] += 1
                print(
                    f'[LINK_CHECKER][ITEM][SUCCESS] Ссылка {processed}/{total} доступна.',
                    flush=True,
                )
            else:
                counts['broken'] += 1
                if table == categories_table:
                    counts['categories_broken'] += 1
                else:
                    counts['products_broken'] += 1
                print(
                    f'[LINK_CHECKER][ITEM][FAILURE] Ссылка {processed}/{total} недоступна '
                    f'(HTTP {status}).', flush=True,
                )
            with engine.begin() as connection:
                update_url_status(connection, table, url, status)
            report(
                total_count=total, candidate_count=total, processed_count=processed,
                error_count=counts['broken'],
                message=f'Проверено {processed} из {total}',
            )
    finally:
        engine.dispose()

    result = LinkCheckerResult(
        total=total,
        working=counts['working'],
        broken=counts['broken'],
        categories_broken=counts['categories_broken'],
        products_broken=counts['products_broken'],
    )
    _check_stop(stop_event, 'FINISH')
    print(
        f'[LINK_CHECKER][FINISH][SUCCESS] Проверено: {total}; рабочих: '
        f'{counts["working"]}; битых: {counts["broken"]} '
        f'(категорий: {counts["categories_broken"]}, товаров: '
        f'{counts["products_broken"]}).', flush=True,
    )
    report(
        total_count=total, candidate_count=total, processed_count=total,
        error_count=counts['broken'],
        message='Проверка ссылок завершена.',
    )
    return result


__all__ = [
    'DEFAULT_WORKER_COUNT',
    'MAX_WORKER_COUNT',
    'LinkCheckerResult',
    'LinkCheckerStopped',
    'run_link_checker',
]
