"""Универсальный сценарий «Менеджер ссылок».

Принимает список URL (из текста или XLSX), проверяет их работоспособность,
делит на категорийные и продуктовые по числу слэшей в адресе и записывает их
в соответствующие таблицы базы сайта. При добавлении в ``status_url`` сразу
сохраняется фактический HTTP-код проверки. Режим ``remove`` удаляет найденные URL.

Сетевая проверка доступности выполняется параллельно в ограниченном пуле
потоков (``worker_count``), а запись в базу и обновление прогресса идут
последовательно в управляющем потоке.

Движок не привязан к конкретному сайту: профиль берётся из ``site_config``,
а при его отсутствии подбирается по домену первого переданного URL.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.engine import make_url

from config.config import get_database_url, SITE_CONFIGS
from modules.site_tools.url_status_checker import get_url_status
from shared.database import create_database_engine, normalize_database_url
from shared.parallel_tasks import iter_parallel_tasks

ACTION_ADD = 'add'
ACTION_REMOVE = 'remove'
ACTIONS = {ACTION_ADD, ACTION_REMOVE}

CHECK_ATTEMPTS = 5
CHECK_PAUSE_SECONDS = 2
CHECK_BACKOFF_MULTIPLIER = 2
MIN_ITERATION_DELAY_SECONDS = 2
DEFAULT_WORKER_COUNT = 5
MAX_WORKER_COUNT = 10

TYPE_CATEGORY = 'category'
TYPE_PRODUCT = 'product'


class LinkManagerStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class LinkManagerResult:
    """Сводка обработки ссылок; часть счётчиков зависит от действия."""

    action: str
    total: int
    working: int
    broken: int
    unclassified: int
    categories_added: int
    products_added: int
    categories_skipped: int
    products_skipped: int
    categories_removed: int
    products_removed: int
    categories_not_found: int
    products_not_found: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[LINK_MANAGER][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise LinkManagerStopped('Обработка ссылок остановлена.')


def _sleep_between_iterations(stop_event: threading.Event | None, stage: str) -> None:
    """Выдерживает паузу между ссылками и прерывает её по сигналу остановки."""
    if stop_event is not None:
        if stop_event.wait(MIN_ITERATION_DELAY_SECONDS):
            _check_stop(stop_event, stage)
    else:
        time.sleep(MIN_ITERATION_DELAY_SECONDS)


def _site_config(url: str) -> Mapping[str, str]:
    print('[LINK_MANAGER][SITE_CONFIG][START] Подбор конфигурации по домену ссылки.', flush=True)
    hostname = (urlsplit(url).hostname or '').casefold().removeprefix('www.')
    for site_config in SITE_CONFIGS.values():
        configured_domain = str(site_config['domain']).casefold()
        if hostname == configured_domain or hostname.endswith(f'.{configured_domain}'):
            print(
                f'[LINK_MANAGER][SITE_CONFIG][SUCCESS] Выбран профиль для домена '
                f'{site_config["domain"]}.', flush=True,
            )
            return site_config
    print(
        f'[LINK_MANAGER][SITE_CONFIG][FAILURE] Не задана конфигурация для домена '
        f'{hostname or "пустой"}.', flush=True,
    )
    raise ValueError('Для домена сайта не задана конфигурация менеджера ссылок.')


def _classify_url(url: str, site_config: Mapping[str, str]) -> str:
    """Возвращает ``category``, ``product`` или ``unknown`` по числу слэшей URL."""
    slash_count = url.count('/')
    category_count = int(site_config.get('category_slash_count', 5))
    product_count = int(site_config.get('product_slash_count', 6))
    if slash_count == category_count:
        return TYPE_CATEGORY
    if slash_count == product_count:
        return TYPE_PRODUCT
    return 'unknown'


def _database_engine(site_config: Mapping[str, str]):
    """Создаёт движок для выделенной базы сайта из DATABASE_URL."""
    database_url = get_database_url()
    if not database_url:
        print('[LINK_MANAGER][DB][FAILURE] Переменная DATABASE_URL не задана.', flush=True)
        raise ValueError('Переменная DATABASE_URL не задана.')
    database_name = str(site_config.get('database_name', '')).strip()
    if not database_name:
        print('[LINK_MANAGER][DB][FAILURE] Для сайта не задано имя базы данных.', flush=True)
        raise ValueError('Для сайта не задано имя базы данных.')
    url = make_url(normalize_database_url(database_url)).set(database=database_name)
    print(
        f'[LINK_MANAGER][DB][SUCCESS] Подключение к базе {database_name}.', flush=True,
    )
    return create_database_engine(url.render_as_string(hide_password=False))


def _table_for(site_config: Mapping[str, str], url_type: str) -> str:
    if url_type == TYPE_CATEGORY:
        return str(site_config.get('categories_table', 'categories'))
    if url_type == TYPE_PRODUCT:
        return str(site_config.get('products_table', 'products'))
    raise ValueError('Неизвестный тип ссылки.')


def _url_exists(connection, table: str, url: str) -> bool:
    statement = text(f'SELECT 1 FROM "{table}" WHERE url = :url')
    return connection.execute(statement, {'url': url}).first() is not None


def _insert_url(connection, table: str, url: str, status: int) -> None:
    connection.execute(
        text(f'INSERT INTO "{table}" (url, status_url) VALUES (:url, :status)'),
        {'url': url, 'status': status},
    )


def _delete_url(connection, table: str, url: str) -> int:
    result = connection.execute(
        text(f'DELETE FROM "{table}" WHERE url = :url'), {'url': url},
    )
    return int(result.rowcount or 0)


def _normalize_urls(urls: list[str]) -> list[str]:
    """Возвращает уникальные непустые URL без хвостовых пробелов."""
    seen: set[str] = set()
    normalized: list[str] = []
    for raw_url in urls:
        url = raw_url.strip()
        if not url or url in seen:
            continue
        seen.add(url)
        normalized.append(url)
    return normalized


def _check_status(url: str) -> int:
    """Возвращает фактический HTTP-код ссылки (0 при недоступности).

    Проверка выполняется с ``CHECK_ATTEMPTS`` попытками и растущим интервалом;
    сетевые сбои и непубличные адреса трактуются как недоступность без исключения.
    """
    return get_url_status(
        url,
        timeout_seconds=15,
        attempts=CHECK_ATTEMPTS,
        pause_seconds=CHECK_PAUSE_SECONDS,
        backoff_multiplier=CHECK_BACKOFF_MULTIPLIER,
    )


def run_link_manager(
    urls: list[str],
    action: str,
    *,
    site_config: Mapping[str, str] | None = None,
    worker_count: int = DEFAULT_WORKER_COUNT,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> LinkManagerResult:
    """Проверяет, классифицирует и сохраняет либо удаляет ссылки сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    Проверка доступности выполняется параллельно в ``worker_count`` потоков;
    запись в базу идёт последовательно, чтобы сохранить порядок транзакций.
    Рабочие ссылки вставляются вместе с фактическим HTTP-кодом в ``status_url``.
    """
    print(f'[LINK_MANAGER][START][SUCCESS] Запуск менеджера ссылок; действие: {action}.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if action not in ACTIONS:
        raise ValueError('Некорректное действие менеджера ссылок.')
    if isinstance(worker_count, bool) or not isinstance(worker_count, int) or not 1 <= worker_count <= MAX_WORKER_COUNT:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKER_COUNT}.')
    normalized = _normalize_urls(urls)
    if not normalized:
        print('[LINK_MANAGER][INPUT][FAILURE] Не передано ни одной ссылки.', flush=True)
        raise ValueError('Добавь ссылки в поле списка или загрузи XLSX-файл.')
    if site_config is None:
        site_config = _site_config(normalized[0])
    print(
        f"[LINK_MANAGER][CONFIG][SUCCESS] Используется профиль "
        f"{site_config['domain']}; потоков: {worker_count}.", flush=True,
    )

    total = len(normalized)
    # Счётчики сводки ведутся через изменяемый словарь.
    counts = {
        'working': 0, 'broken': 0, 'unclassified': 0,
        'categories_added': 0, 'products_added': 0,
        'categories_skipped': 0, 'products_skipped': 0,
        'categories_removed': 0, 'products_removed': 0,
        'categories_not_found': 0, 'products_not_found': 0,
    }

    engine = _database_engine(site_config)
    try:
        if action == ACTION_ADD:
            processed = 0
            # Сетевая проверка идёт в воркерах; классификация и запись — здесь.
            for result in iter_parallel_tasks(
                normalized,
                worker_count,
                _check_status,
                stop_event=stop_event,
                worker_delay_seconds=MIN_ITERATION_DELAY_SECONDS,
                thread_name_prefix='link-manager-check',
            ):
                _check_stop(stop_event, 'ITEM')
                url = result.item
                processed += 1
                status_code = result.value
                if result.error is not None or status_code != 200:
                    counts['broken'] += 1
                    print(
                        f'[LINK_MANAGER][ITEM][FAILURE] Ссылка {processed}/{total} недоступна '
                        f'(HTTP {status_code if status_code is not None else "—"}).',
                        flush=True,
                    )
                else:
                    counts['working'] += 1
                    url_type = _classify_url(url, site_config)
                    if url_type not in (TYPE_CATEGORY, TYPE_PRODUCT):
                        counts['unclassified'] += 1
                        print(
                            f'[LINK_MANAGER][ITEM][SKIP] Ссылка {processed}/{total} не '
                            f'соответствует числу слэшей категории или товара.', flush=True,
                        )
                    else:
                        prefix = 'categories' if url_type == TYPE_CATEGORY else 'products'
                        table = _table_for(site_config, url_type)
                        with engine.begin() as connection:
                            if _url_exists(connection, table, url):
                                counts[f'{prefix}_skipped'] += 1
                                print(
                                    f'[LINK_MANAGER][ITEM][SKIP] Ссылка {processed}/{total} '
                                    f'уже есть в таблице {table}.', flush=True,
                                )
                            else:
                                _insert_url(connection, table, url, status_code)
                                counts[f'{prefix}_added'] += 1
                                print(
                                    f'[LINK_MANAGER][ITEM][SUCCESS] Ссылка {processed}/{total} '
                                    f'добавлена в таблицу {table} (HTTP {status_code}).', flush=True,
                                )
                report(
                    total_count=total, candidate_count=total, processed_count=processed,
                    error_count=counts['broken'],
                    message=f'Обработано {processed} из {total}',
                )
        else:
            # Удаление не требует сетевых проверок и обрабатывается последовательно.
            for index, url in enumerate(normalized, start=1):
                _check_stop(stop_event, 'ITEM')
                url_type = _classify_url(url, site_config)
                if url_type not in (TYPE_CATEGORY, TYPE_PRODUCT):
                    counts['unclassified'] += 1
                    print(
                        f'[LINK_MANAGER][ITEM][SKIP] Ссылка {index}/{total} не '
                        f'соответствует числу слэшей категории или товара.', flush=True,
                    )
                else:
                    prefix = 'categories' if url_type == TYPE_CATEGORY else 'products'
                    table = _table_for(site_config, url_type)
                    with engine.begin() as connection:
                        deleted = _delete_url(connection, table, url)
                    if deleted:
                        counts[f'{prefix}_removed'] += 1
                        print(
                            f'[LINK_MANAGER][ITEM][SUCCESS] Ссылка {index}/{total} '
                            f'удалена из таблицы {table}.', flush=True,
                        )
                    else:
                        counts[f'{prefix}_not_found'] += 1
                        print(
                            f'[LINK_MANAGER][ITEM][SKIP] Ссылка {index}/{total} '
                            f'не найдена в таблице {table}.', flush=True,
                        )

                report(
                    total_count=total, candidate_count=total, processed_count=index,
                    error_count=counts['broken'],
                    message=f'Обработано {index} из {total}',
                )
                if index < total:
                    _sleep_between_iterations(stop_event, 'ITEM')

    finally:
        engine.dispose()

    final_result = LinkManagerResult(
        action=action,
        total=total,
        working=counts['working'],
        broken=counts['broken'],
        unclassified=counts['unclassified'],
        categories_added=counts['categories_added'],
        products_added=counts['products_added'],
        categories_skipped=counts['categories_skipped'],
        products_skipped=counts['products_skipped'],
        categories_removed=counts['categories_removed'],
        products_removed=counts['products_removed'],
        categories_not_found=counts['categories_not_found'],
        products_not_found=counts['products_not_found'],
    )
    _check_stop(stop_event, 'FINISH')
    print(
        f'[LINK_MANAGER][FINISH][SUCCESS] Обработано: {total}; рабочих: {counts["working"]}; '
        f'битых: {counts["broken"]}; неклассифицировано: {counts["unclassified"]}.',
        flush=True,
    )
    report(
        total_count=total, candidate_count=total, processed_count=total,
        error_count=counts['broken'],
        message='Обработка ссылок завершена.',
    )
    return final_result


__all__ = [
    'ACTION_ADD',
    'ACTION_REMOVE',
    'DEFAULT_WORKER_COUNT',
    'MAX_WORKER_COUNT',
    'LinkManagerResult',
    'LinkManagerStopped',
    'run_link_manager',
]
