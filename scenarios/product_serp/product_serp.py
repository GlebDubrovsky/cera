"""Универсальный сценарий «Поиск SERP».

Сценарий выбирает товары с пустым ``description``, непустым ``keyword`` и
пустыми колонками ``comp_yandex``/``comp_google``, затем параллельно собирает
URL органической выдачи: до пяти попыток Yandex, а Google используется один
раз как резерв, только если все попытки Yandex завершились неудачей.

Движок не привязан к сайту: профиль передаётся через ``site_config`` (имя базы
и таблица товаров). Запись ведётся по ключу ``url``.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from modules.xmlriver.service import run_module
from shared.parallel_tasks import iter_parallel_tasks
from shared.site_db import fetch_serp_candidates, site_database_engine, update_serp_urls

MAX_WORKERS = 10
ERRORS_PER_WORKER = 5
DEFAULT_TOP_N = 20
DEFAULT_REQUEST_DELAY_SECONDS = 1.5
DEFAULT_ATTEMPTS_YANDEX = 5


@dataclass(frozen=True)
class ProductSerpResult:
    """Сводка сбора SERP-URL."""

    total: int
    candidate_count: int
    processed: int
    saved: int
    failed: int


def _extract_urls(value: Any) -> list[str] | None:
    """Извлекает URL из корректного ответа XMLRiver; ``None`` — ошибка модуля."""
    if (
        not isinstance(value, list)
        or len(value) != 1
        or not isinstance(value[0], dict)
        or value[0].get('error')
    ):
        return None
    results = value[0].get('results')
    if not isinstance(results, list):
        return None
    return [
        result['url'].strip()
        for result in results
        if isinstance(result, dict)
        and isinstance(result.get('url'), str)
        and result['url'].strip()
    ]


def run_product_serp(
    site_config: Mapping[str, object] | None = None,
    worker_count: int = 1,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
    search_runner: Callable[..., list[dict[str, Any]]] = run_module,
    top_n: int = DEFAULT_TOP_N,
    request_delay_seconds: float = DEFAULT_REQUEST_DELAY_SECONDS,
) -> ProductSerpResult:
    """Собирает SERP-URL конкурентов и сохраняет их в таблицу товаров сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    """
    print('[PRODUCT_SERP][START][SUCCESS] Запуск сбора SERP.', flush=True)
    report = progress_callback or (lambda **_: None)
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKERS}.')
    if site_config is None:
        raise ValueError('Для сбора SERP требуется конфигурация сайта.')

    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    print(
        f'[PRODUCT_SERP][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    cancellation = stop_event or threading.Event()
    error_limit = ERRORS_PER_WORKER * worker_count
    engine = site_database_engine(site_config, 'PRODUCT_SERP')
    try:
        with engine.connect() as connection:
            candidates = fetch_serp_candidates(connection, products_table)
            total_count = len(candidates)

        candidate_count = len(candidates)
        processed_count = 0
        saved_count = 0
        consecutive_error_count = 0
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=0,
            error_count=0,
            message=(
                'Подходящих товаров нет'
                if candidate_count == 0
                else f'Подготовлена очередь; потоков: {worker_count}.'
            ),
        )
        print(
            f'[PRODUCT_SERP][TOTAL][INFO] Подходящих товаров: {candidate_count}; '
            f'потоков: {worker_count}; порог ошибок подряд: {error_limit}.',
            flush=True,
        )
        if candidate_count == 0:
            print('[PRODUCT_SERP][FINISH][SUCCESS] Сбор SERP не требуется.', flush=True)
            return ProductSerpResult(
                total=0, candidate_count=0, processed=0, saved=0, failed=0,
            )

        def search_candidate(item: tuple[int, tuple[str, str]]) -> tuple[str, dict[str, list[str]], bool]:
            """Ищет URL для одного товара; возвращает ``(url, results, interrupted)``."""
            candidate_index, (url, keyword) = item
            results: dict[str, list[str]] = {}
            last_request_at: float | None = None

            for module_id, column_name, max_attempts in (
                ('serp', 'comp_yandex', DEFAULT_ATTEMPTS_YANDEX),
                ('google_serp', 'comp_google', 1),
            ):
                for attempt in range(1, max_attempts + 1):
                    if cancellation.is_set():
                        return url, results, True
                    if last_request_at is not None:
                        remaining_delay = max(
                            0.0, request_delay_seconds - (time.monotonic() - last_request_at)
                        )
                        if cancellation.wait(remaining_delay):
                            return url, results, True

                    print(
                        f'[PRODUCT_SERP][SEARCH][START] Товар {candidate_index}/{candidate_count}: '
                        f'{module_id}, попытка {attempt}/{max_attempts}.',
                        flush=True,
                    )
                    try:
                        module_results = search_runner(module_id, [keyword], top_n=top_n)
                    except Exception as error:
                        urls = None
                        failure_detail = type(error).__name__
                    else:
                        urls = _extract_urls(module_results)
                        failure_detail = 'некорректный ответ' if urls is None else ''
                    last_request_at = time.monotonic()

                    if urls is not None:
                        results[column_name] = urls
                        print(
                            f'[PRODUCT_SERP][SEARCH][SUCCESS] Товар {candidate_index}/{candidate_count}: '
                            f'{module_id}, попытка {attempt}/{max_attempts}, URL: {len(urls)}.',
                            flush=True,
                        )
                        break
                    print(
                        f'[PRODUCT_SERP][SEARCH][FAILURE] Товар {candidate_index}/{candidate_count}: '
                        f'{module_id}, попытка {attempt}/{max_attempts}, {failure_detail}.',
                        flush=True,
                    )

                if results:
                    break
            return url, results, False

        for task_result in iter_parallel_tasks(
            enumerate(candidates, start=1),
            worker_count,
            search_candidate,
            stop_event=cancellation,
            thread_name_prefix='lorshop-serp',
        ):
            _, (url, _keyword) = task_result.item
            if task_result.error is not None:
                url_value, results, interrupted = url, {}, False
            elif task_result.value is None:
                url_value, results, interrupted = url, {}, False
            else:
                url_value, results, interrupted = task_result.value

            if interrupted:
                continue
            if results:
                with engine.begin() as connection:
                    update_serp_urls(connection, products_table, url_value, results)
                saved_count += 1
                consecutive_error_count = 0
                outcome = 'SUCCESS'
            else:
                consecutive_error_count += 1
                outcome = 'FAILURE'

            processed_count += 1
            reached_error_limit = consecutive_error_count >= error_limit
            message = (
                f'Обработано {processed_count} из {candidate_count}; '
                f'ошибок подряд: {consecutive_error_count} из {error_limit}.'
            )
            if reached_error_limit:
                message = f'Остановлено: {error_limit} строк подряд без успешного ответа.'
                cancellation.set()
            report(
                total_count=candidate_count,
                candidate_count=candidate_count,
                processed_count=processed_count,
                error_count=consecutive_error_count,
                message=message,
            )
            print(
                f'[PRODUCT_SERP][PRODUCT][{outcome}] Обработано {processed_count}/{candidate_count}; '
                f'ошибок подряд: {consecutive_error_count}/{error_limit}.',
                flush=True,
            )
            if reached_error_limit:
                print(
                    f'[PRODUCT_SERP][CIRCUIT_BREAKER][STOPPED] '
                    f'{error_limit} строк подряд без ответа от обоих провайдеров.',
                    flush=True,
                )

        final_status = 'stopped' if cancellation.is_set() else 'completed'
        print(
            f'[PRODUCT_SERP][FINISH][{final_status.upper()}] Обработано: {processed_count}; '
            f'сохранено: {saved_count}; ошибок подряд: {consecutive_error_count}.',
            flush=True,
        )
        return ProductSerpResult(
            total=total_count,
            candidate_count=candidate_count,
            processed=processed_count,
            saved=saved_count,
            failed=consecutive_error_count,
        )
    finally:
        engine.dispose()


__all__ = ['ProductSerpResult', 'run_product_serp']
