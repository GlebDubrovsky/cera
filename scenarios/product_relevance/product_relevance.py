"""Универсальный сценарий «Стартовая релевантность».

Сценарий выбирает товары с пустым ``description`` и ``important_words``, у
которых уже есть URL конкурентов в ``comp_yandex`` или ``comp_google``, и
рассчитывает метрики целевой страницы и важные слова конкурентов через
``modules.relevance_analyzer.run_analysis``. Результат записывается в
``score_before``, ``reach_before``, ``density_before`` и ``important_words``.

Движок не привязан к сайту: профиль передаётся через ``site_config``. Запись
ведётся по ключу ``url``. Общие хелперы нормализации URL и выбора конкурентов
переиспользуются из сценария Vilmed.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from config.config import RELEVANCE_EXCLUDED_WORDS
from modules.relevance_analyzer import run_analysis
from scenarios.vilmed_product_desc.vilmed_product_desc_relevance import (
    competitors,
    parse_url_list,
    target_metrics,
)
from shared.parallel_tasks import iter_parallel_tasks
from shared.site_db import (
    fetch_relevance_candidates,
    site_database_engine,
    update_relevance_metrics,
)

MAX_WORKERS = 5


@dataclass(frozen=True)
class ProductRelevanceResult:
    """Сводка расчёта метрик релевантности."""

    total: int
    candidate_count: int
    processed: int
    saved: int
    failed: int
    words_found: int


def _select_important_words(result: Any) -> list[str]:
    """Выбирает слова по показателям конкурентного покрытия анализатора."""
    return [
        representative
        for representative, forms in result.word_forms.items()
        if forms.get('total', {}).get('number_occurrences', 0) >= 3
        and forms.get('total', {}).get('avg_in_total_competitors', 0) >= 1
        and forms.get('total', {}).get('total_repeat_main_page', 0) == 0
    ]


def run_product_relevance(
    site_config: Mapping[str, object] | None = None,
    worker_count: int = 1,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
    analysis_runner: Callable[[Mapping[str, Any]], Any] = run_analysis,
) -> ProductRelevanceResult:
    """Анализирует товары с SERP-URL параллельно и сохраняет метрики.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    """
    print('[PRODUCT_RELEVANCE][START][SUCCESS] Запуск расчёта релевантности.', flush=True)
    report = progress_callback or (lambda **_: None)
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKERS}.')
    if site_config is None:
        raise ValueError('Для расчёта релевантности требуется конфигурация сайта.')

    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    print(
        f'[PRODUCT_RELEVANCE][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    cancellation = stop_event or threading.Event()
    engine = site_database_engine(site_config, 'PRODUCT_RELEVANCE')
    try:
        with engine.connect() as connection:
            rows = fetch_relevance_candidates(connection, products_table)
            total_count = len(rows)

        candidates = [
            row for row in rows
            if parse_url_list(row['comp_yandex']) or parse_url_list(row['comp_google'])
        ]
        candidate_count = len(candidates)
        processed_count = 0
        saved_count = 0
        error_count = 0
        words_found = 0
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=0,
            error_count=0,
            message=(
                'Подходящих товаров нет'
                if candidate_count == 0
                else f'Потоков анализа: {worker_count}.'
            ),
        )
        print(
            f'[PRODUCT_RELEVANCE][TOTAL][INFO] Подходящих товаров: {candidate_count} из '
            f'{total_count}; потоков: {worker_count}.',
            flush=True,
        )
        if candidate_count == 0:
            print('[PRODUCT_RELEVANCE][FINISH][SUCCESS] Анализ не требуется.', flush=True)
            return ProductRelevanceResult(
                total=0, candidate_count=0, processed=0, saved=0, failed=0, words_found=0,
            )

        def analyze_candidate(item: tuple[int, Mapping[str, Any]]) -> tuple[str, dict[str, Any] | None, int, str | None, bool]:
            index, row = item
            url = str(row['url']).strip()
            if cancellation.is_set():
                return url, None, 0, None, True
            print(
                f'[PRODUCT_RELEVANCE][PRODUCT][START] Товар {index}/{candidate_count}; url={url}.',
                flush=True,
            )
            try:
                target_url = url
                keyword = str(row['keyword'] or '').strip()
                competitor_urls = competitors(row, target_url)
                if not target_url or not keyword or not competitor_urls:
                    raise ValueError('Недостаточно корректных URL или сайтов-конкурентов после фильтрации.')
                result = analysis_runner({
                    'link': target_url,
                    'phrase': keyword,
                    'sites': competitor_urls,
                    'list_words': RELEVANCE_EXCLUDED_WORDS,
                })
                score, reach, density = target_metrics(result)
                important_words = _select_important_words(result)
                values: dict[str, Any] = {
                    'score_before': score,
                    'reach_before': reach,
                    'density_before': density,
                }
                if important_words:
                    values['important_words'] = json.dumps(important_words, ensure_ascii=False)
                return url, values, len(important_words), None, False
            except Exception as error:
                return url, None, 0, type(error).__name__, False

        for task_result in iter_parallel_tasks(
            enumerate(candidates, start=1),
            worker_count,
            analyze_candidate,
            stop_event=cancellation,
            thread_name_prefix='lorshop-relevance',
        ):
            index, row = task_result.item
            if task_result.error is not None:
                url, values, word_count, failure, interrupted = (
                    str(row['url']).strip(), None, 0, type(task_result.error).__name__, False,
                )
            elif task_result.value is None:
                url, values, word_count, failure, interrupted = (
                    str(row['url']).strip(), None, 0, 'RuntimeError', False,
                )
            else:
                url, values, word_count, failure, interrupted = task_result.value

            if interrupted:
                continue
            processed_count += 1
            if failure is None and values is not None:
                try:
                    with engine.begin() as connection:
                        update_relevance_metrics(connection, products_table, url, values)
                    saved_count += 1
                    words_found += word_count
                except Exception as write_error:
                    failure = type(write_error).__name__

            outcome = 'SUCCESS'
            if failure is not None:
                error_count += 1
                outcome = 'FAILURE'
                print(
                    f'[PRODUCT_RELEVANCE][ANALYSIS][FAILURE] url={url}; ошибка: {failure}.',
                    flush=True,
                )
            else:
                print(
                    f'[PRODUCT_RELEVANCE][ANALYSIS][SUCCESS] url={url}; важных слов: {word_count}.',
                    flush=True,
                )
            report(
                total_count=candidate_count,
                candidate_count=candidate_count,
                processed_count=processed_count,
                error_count=error_count,
                message=f'Обработано {processed_count} из {candidate_count}; ошибок: {error_count}.',
            )
            print(
                f'[PRODUCT_RELEVANCE][PRODUCT][{outcome}] Обработано {processed_count}/{candidate_count}; '
                f'url={url}; ошибок: {error_count}.',
                flush=True,
            )

        final_status = 'stopped' if cancellation.is_set() else 'completed'
        print(
            f'[PRODUCT_RELEVANCE][FINISH][{final_status.upper()}] Обработано: {processed_count}; '
            f'сохранено: {saved_count}; ошибок: {error_count}.',
            flush=True,
        )
        return ProductRelevanceResult(
            total=total_count,
            candidate_count=candidate_count,
            processed=processed_count,
            saved=saved_count,
            failed=error_count,
            words_found=words_found,
        )
    finally:
        engine.dispose()


__all__ = ['ProductRelevanceResult', 'run_product_relevance']
