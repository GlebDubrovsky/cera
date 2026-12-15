"""Универсальный сценарий «Ключевая фраза».

Сценарий читает из таблицы товаров выделенной базы сайта рабочие товары
(``status_url = 200``), у которых ещё не заполнена колонка ``keyword``, собирает
пары ``product_id: product_name`` по 15 штук и отправляет их в нейросеть.
Ответ модели — HTML-список ``<ul class="product_list">``, где у каждого ``<li>``
в атрибуте ``id`` стоит идентификатор товара, а в тексте — ключевая фраза.
Прошедшие валидацию фразы записываются обратно в колонку ``keyword``.

Движок не привязан к сайту: профиль передаётся через ``site_config`` (имя базы
и таблица товаров). Провайдер и модель нейросети задаются переменными
окружения ``PRODUCT_KEYWORDS_PROVIDER`` и ``PRODUCT_KEYWORDS_MODEL`` с разумными
значениями по умолчанию.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from bs4 import BeautifulSoup

from modules.openai_api import chat_completion_with_retries
from modules.openai_api.retry import OpenAIRequestCancelledError
from shared.parallel_tasks import iter_parallel_tasks
from shared.prompt_templates import load_prompt_template, render_prompt_template
from shared.site_db import (
    fetch_products_without_keyword,
    site_database_engine,
    update_keyword,
)
from shared.text_extraction import TextExtractionError, extract_between_markers

KEYWORDS_PROMPT = 'prompt_change_products_keywords.md'
KEYWORDS_START = '<ul class="product_list">'
KEYWORDS_END = '</ul>'
BATCH_SIZE = 15
MIN_ITERATION_DELAY_SECONDS = 2
MAX_WORKERS = 5
DEFAULT_WORKERS = 5

DEFAULT_PROVIDER_ID = os.getenv('PRODUCT_KEYWORDS_PROVIDER', 'deepseek').strip() or 'deepseek'
DEFAULT_MODEL = os.getenv('PRODUCT_KEYWORDS_MODEL', 'deepseek-v4.1-flash').strip() or None
DEFAULT_TEMPERATURE = 0.3
DEFAULT_MAX_TOKENS = 30000


class ProductKeywordsStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class ProductKeywordsResult:
    """Сводка генерации ключевых фраз."""

    total: int
    batches: int
    processed: int
    saved: int
    failed: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[PRODUCT_KEYWORDS][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise ProductKeywordsStopped('Генерация ключевых фраз остановлена.')


def _extract_keywords(answer: str) -> str:
    """Валидатор ответа: обрезает всё до и после HTML-списка товаров.

    Требует, чтобы ответ начинался с ``<ul class="product_list">``, заканчивался
    ``</ul>`` и содержал хотя бы один ``<li>``. Лишние символы по краям
    отбрасываются через ``extract_between_markers``.
    """
    print(
        f'[PRODUCT_KEYWORDS][KEYWORDS_VALIDATE][START] Проверка ответа модели; '
        f'символов: {len(answer)}.', flush=True,
    )
    try:
        fragment = extract_between_markers(answer, KEYWORDS_START, KEYWORDS_END)
    except TextExtractionError as error:
        print(
            '[PRODUCT_KEYWORDS][KEYWORDS_VALIDATE][FAILURE] Ответ не содержит '
            'требуемый HTML-список товаров.', flush=True,
        )
        raise ValueError(str(error)) from None
    if '<li' not in fragment:
        print(
            '[PRODUCT_KEYWORDS][KEYWORDS_VALIDATE][FAILURE] Список товаров пуст.',
            flush=True,
        )
        raise ValueError('Модель вернула пустой список товаров.')
    print(
        f'[PRODUCT_KEYWORDS][KEYWORDS_VALIDATE][SUCCESS] Фрагмент списка: '
        f'{len(fragment)} символов.', flush=True,
    )
    return fragment


def _parse_keywords(fragment: str) -> dict[str, str]:
    """Разбирает валидированный список в словарь ``{product_id: keyword}``."""
    document = BeautifulSoup(fragment, 'html.parser')
    parsed: dict[str, str] = {}
    for item in document.select('ul.product_list > li'):
        product_id = str(item.get('id', '')).strip()
        keyword = item.get_text(' ', strip=True)
        if product_id and keyword:
            parsed[product_id] = keyword
    return parsed


def _completion(
    prompt: str,
    *,
    provider_id: str | None,
    model: str | None,
    temperature: float | None,
    max_tokens: int | None,
    response_validator: Callable[[str], str],
    stop_event: threading.Event | None,
) -> str:
    print(
        f'[PRODUCT_KEYWORDS][COMPLETION][START] Вызов chat_completion_with_retries; '
        f'символов запроса: {len(prompt)}.', flush=True,
    )
    try:
        result = chat_completion_with_retries(
            [{'role': 'user', 'content': prompt}],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            provider_id=provider_id,
            timeout_seconds=300,
            response_validator=response_validator,
            stop_event=stop_event,
        )
    except OpenAIRequestCancelledError as error:
        raise ProductKeywordsStopped(
            'Генерация ключевых фраз остановлена во время повтора запроса.',
        ) from error
    _check_stop(stop_event, 'MODEL')
    if not isinstance(result, str):
        print(
            f'[PRODUCT_KEYWORDS][COMPLETION][FAILURE] Валидатор вернул не строку: '
            f'{type(result).__name__}.', flush=True,
        )
        raise TypeError('Валидатор ответа должен возвращать строку.')
    print(
        f'[PRODUCT_KEYWORDS][COMPLETION][SUCCESS] chat_completion_with_retries '
        f'вернула {len(result)} символов.', flush=True,
    )
    return result


def run_product_keywords(
    site_config: Mapping[str, object] | None = None,
    *,
    provider_id: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    worker_count: int = DEFAULT_WORKERS,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductKeywordsResult:
    """Генерирует ключевые фразы для товаров и записывает их в базу сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    Пачки товаров обрабатываются параллельно (до ``MAX_WORKERS`` потоков),
    а запись фраз в базу выполняется последовательно в управляющем потоке.
    """
    print('[PRODUCT_KEYWORDS][START][SUCCESS] Запуск генерации ключевых фраз.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if site_config is None:
        raise ValueError('Для генерации ключевых фраз требуется конфигурация сайта.')
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKERS}.')
    cancellation = stop_event or threading.Event()

    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    print(
        f'[PRODUCT_KEYWORDS][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    engine = site_database_engine(site_config, 'PRODUCT_KEYWORDS')
    try:
        with engine.connect() as connection:
            pairs = fetch_products_without_keyword(connection, products_table)

        if not pairs:
            print(
                '[PRODUCT_KEYWORDS][INPUT][FAILURE] Нет рабочих товаров без ключевой '
                'фразы.', flush=True,
            )
            raise ValueError('Нет товаров для генерации ключевых фраз (status_url=200 и keyword пусто).')

        batches = [
            pairs[index:index + BATCH_SIZE]
            for index in range(0, len(pairs), BATCH_SIZE)
        ]
        total = len(pairs)
        batch_total = len(batches)
        print(
            f'[PRODUCT_KEYWORDS][TOTAL][INFO] Товаров: {total}; пачек по '
            f'{BATCH_SIZE}: {batch_total}.', flush=True,
        )
        report(
            total_count=batch_total, candidate_count=batch_total, processed_count=0,
            error_count=0, message=f'Найдено товаров: {total}; пачек: {batch_total}.',
        )

        counts = {'saved': 0, 'failed': 0}
        processed_count = 0

        def generate_batch(
            batch_item: tuple[int, list[tuple[str, str]]],
        ) -> tuple[int, dict[str, str]]:
            """Готовит промпт и получает ключевые фразы для одной пачки (в воркере)."""
            batch_index, batch = batch_item
            _check_stop(cancellation, 'BATCH')
            print(
                f'[PRODUCT_KEYWORDS][BATCH][START] Пачка {batch_index}/{batch_total}; '
                f'товаров: {len(batch)}.', flush=True,
            )
            product_list = '\n'.join(
                f'{product_id}: {product_name}' for product_id, product_name in batch
            )
            prompt = render_prompt_template(
                load_prompt_template(KEYWORDS_PROMPT),
                {'product_list': product_list},
            )
            answer = _completion(
                prompt,
                provider_id=provider_id or DEFAULT_PROVIDER_ID,
                model=model or DEFAULT_MODEL,
                temperature=temperature if temperature is not None else DEFAULT_TEMPERATURE,
                max_tokens=max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS,
                response_validator=_extract_keywords,
                stop_event=cancellation,
            )
            return batch_index, _parse_keywords(answer)

        for task_result in iter_parallel_tasks(
            enumerate(batches, start=1),
            worker_count,
            generate_batch,
            stop_event=cancellation,
            worker_delay_seconds=MIN_ITERATION_DELAY_SECONDS,
            thread_name_prefix='lorshop-keywords',
        ):
            batch_index, batch = task_result.item
            if isinstance(task_result.error, ProductKeywordsStopped):
                raise task_result.error
            if task_result.error is not None:
                counts['failed'] += 1
                print(
                    f'[PRODUCT_KEYWORDS][BATCH][FAILURE] Пачка {batch_index}/{batch_total}: '
                    f'{type(task_result.error).__name__}.', flush=True,
                )
            else:
                _, keywords = task_result.value
                batch_expected = {product_id for product_id, _ in batch}
                saved_in_batch = 0
                with engine.begin() as connection:
                    for product_id, keyword in keywords.items():
                        if product_id not in batch_expected:
                            print(
                                f'[PRODUCT_KEYWORDS][BATCH][SKIP] ID {product_id} не '
                                f'из текущей пачки, пропущен.', flush=True,
                            )
                            continue
                        saved_in_batch += update_keyword(
                            connection, products_table, product_id, keyword,
                        )
                counts['saved'] += saved_in_batch
                print(
                    f'[PRODUCT_KEYWORDS][BATCH][SUCCESS] Пачка {batch_index}/{batch_total}: '
                    f'записано фраз: {saved_in_batch}.', flush=True,
                )

            processed_count += 1
            report(
                total_count=batch_total, candidate_count=batch_total,
                processed_count=processed_count, error_count=counts['failed'],
                message=f'Обработано пачек {processed_count} из {batch_total}',
            )

        result = ProductKeywordsResult(
            total=total,
            batches=batch_total,
            processed=processed_count,
            saved=counts['saved'],
            failed=counts['failed'],
        )
        _check_stop(stop_event, 'FINISH')
        print(
            f'[PRODUCT_KEYWORDS][FINISH][SUCCESS] Товаров: {total}; пачек: {batch_total}; '
            f'записано фраз: {counts["saved"]}; с ошибками: {counts["failed"]}.',
            flush=True,
        )
        report(
            total_count=batch_total, candidate_count=batch_total, processed_count=processed_count,
            error_count=counts['failed'], message='Генерация ключевых фраз завершена.',
        )
        return result
    finally:
        engine.dispose()


__all__ = [
    'ProductKeywordsResult',
    'ProductKeywordsStopped',
    'run_product_keywords',
]
