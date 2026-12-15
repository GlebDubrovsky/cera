"""Универсальный сценарий «Отбор важных слов».

Сценарий выбирает товары с непустым ``important_words`` и пустым
``select_imp_words``, подставляет название товара и список слов в общий промпт
и просит нейросеть выбрать подходящие слова. Ответ валидируется как
однострочный список через запятую (без разметки) и сохраняется в
``select_imp_words`` как JSON-массив.

Движок не привязан к сайту: профиль передаётся через ``site_config``. Повторы
невалидного ответа выполняет общий инструмент ``chat_completion_with_retries``.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from modules.openai_api import chat_completion_with_retries
from modules.openai_api.retry import OpenAIRequestCancelledError
from shared.parallel_tasks import iter_parallel_tasks
from shared.prompt_templates import load_prompt_template, render_prompt_template
from shared.site_db import (
    fetch_words_selection_candidates,
    site_database_engine,
    update_selected_words,
)

WORDS_PROMPT = 'prompt_select_important_words_3.md'
MIN_ITERATION_DELAY_SECONDS = 2
DEFAULT_TEMPERATURE = 0.1
DEFAULT_MAX_TOKENS = 10000
MAX_WORKERS = 5
DEFAULT_WORKERS = 5

DEFAULT_PROVIDER_ID = os.getenv('WORDS_SELECTION_PROVIDER', 'deepseek').strip() or 'deepseek'
DEFAULT_MODEL = os.getenv('WORDS_SELECTION_MODEL', 'deepseek-v4.1-flash').strip() or None


class ProductWordsSelectionStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class ProductWordsSelectionResult:
    """Сводка отбора важных слов."""

    total: int
    candidate_count: int
    processed: int
    saved: int
    failed: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[PRODUCT_WORDS_SELECTION][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise ProductWordsSelectionStopped('Отбор важных слов остановлен.')


def _parse_word_list(value: object) -> list[str]:
    """Возвращает слова из JSON-массива или пустой список при некорректном поле."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    words = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return words if len(words) == len(value) else []


def _validate_word_list(answer: str, source_word_count: int) -> str:
    """Валидатор ответа: однострочный список через запятую без разметки."""
    print(
        f'[PRODUCT_WORDS_SELECTION][WORDS_VALIDATE][START] Проверка ответа модели; '
        f'символов: {len(answer)}.', flush=True,
    )
    if not isinstance(answer, str) or not answer.strip() or '\n' in answer or '\r' in answer:
        raise ValueError('Ответ должен быть непустым списком в одну строку.')
    if answer.lstrip().startswith(('-', '*', '•', '[', '{')):
        raise ValueError('Ответ содержит разметку вместо простого списка.')
    words = [word.strip() for word in answer.split(',')]
    if any(not word for word in words) or len(words) > source_word_count:
        raise ValueError('Список ответа пуст или длиннее исходного списка.')
    print(
        f'[PRODUCT_WORDS_SELECTION][WORDS_VALIDATE][SUCCESS] Отобрано слов: {len(words)}.',
        flush=True,
    )
    return answer.strip()


def run_product_words_selection(
    site_config: Mapping[str, object] | None = None,
    *,
    provider_id: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    worker_count: int = DEFAULT_WORKERS,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductWordsSelectionResult:
    """Выбирает важные слова для товаров и сохраняет их в базу сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    Товары обрабатываются параллельно (до ``MAX_WORKERS`` потоков), а запись
    результата в базу выполняется последовательно в управляющем потоке.
    """
    print('[PRODUCT_WORDS_SELECTION][START][SUCCESS] Запуск отбора важных слов.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if site_config is None:
        raise ValueError('Для отбора важных слов требуется конфигурация сайта.')
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKERS}.')
    cancellation = stop_event or threading.Event()

    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    print(
        f'[PRODUCT_WORDS_SELECTION][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    engine = site_database_engine(site_config, 'PRODUCT_WORDS_SELECTION')
    try:
        template = load_prompt_template(WORDS_PROMPT)
        with engine.connect() as connection:
            candidates = fetch_words_selection_candidates(connection, products_table)

        candidates = [
            (url, product_name, words)
            for url, product_name, words in candidates
            if len(_parse_word_list(words)) > 1 and product_name
        ]
        candidate_count = len(candidates)
        processed_count = 0
        saved_count = 0
        error_count = 0
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=0,
            error_count=0,
            message=f'Подходящих товаров: {candidate_count}.',
        )
        print(
            f'[PRODUCT_WORDS_SELECTION][TOTAL][INFO] Подходящих товаров: {candidate_count}.',
            flush=True,
        )
        if candidate_count == 0:
            print('[PRODUCT_WORDS_SELECTION][FINISH][SUCCESS] Отбор не требуется.', flush=True)
            return ProductWordsSelectionResult(
                total=0, candidate_count=0, processed=0, saved=0, failed=0,
            )

        def select_words_for_product(
            item: tuple[int, tuple[str, str, str]],
        ) -> tuple[str, list[str]]:
            """Подбирает слова для одного товара (в воркере)."""
            index, (url, product_name, raw_words) = item
            _check_stop(cancellation, 'PRODUCT')
            print(
                f'[PRODUCT_WORDS_SELECTION][PRODUCT][START] Товар {index}/{candidate_count}; '
                f'url={url}.', flush=True,
            )
            words = _parse_word_list(raw_words)
            prompt = render_prompt_template(
                template,
                {'product_name': product_name, 'words_list': ', '.join(words)},
            )
            try:
                answer = chat_completion_with_retries(
                    [{'role': 'user', 'content': prompt}],
                    model=model or DEFAULT_MODEL,
                    temperature=temperature if temperature is not None else DEFAULT_TEMPERATURE,
                    max_tokens=max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS,
                    provider_id=provider_id or DEFAULT_PROVIDER_ID,
                    timeout_seconds=300,
                    response_validator=lambda text: _validate_word_list(text, len(words)),
                    stop_event=cancellation,
                )
            except OpenAIRequestCancelledError as error:
                raise ProductWordsSelectionStopped(
                    'Отбор важных слов остановлен во время повтора запроса.',
                ) from error
            selected_words = [word.strip() for word in answer.split(',') if word.strip()]
            return url, selected_words

        for task_result in iter_parallel_tasks(
            enumerate(candidates, start=1),
            worker_count,
            select_words_for_product,
            stop_event=cancellation,
            worker_delay_seconds=MIN_ITERATION_DELAY_SECONDS,
            thread_name_prefix='lorshop-words-selection',
        ):
            index, (url, product_name, _raw_words) = task_result.item
            if isinstance(task_result.error, ProductWordsSelectionStopped):
                raise task_result.error
            if task_result.error is not None:
                error_count += 1
                print(
                    f'[PRODUCT_WORDS_SELECTION][PRODUCT][FAILURE] Товар {index}/{candidate_count}; '
                    f'url={url}; ошибка: {type(task_result.error).__name__}.', flush=True,
                )
            else:
                _, selected_words = task_result.value
                with engine.begin() as connection:
                    update_selected_words(connection, products_table, url, selected_words)
                saved_count += 1
                print(
                    f'[PRODUCT_WORDS_SELECTION][PRODUCT][SUCCESS] Товар {index}/{candidate_count}; '
                    f'url={url}; отобрано слов: {len(selected_words)}.', flush=True,
                )

            processed_count += 1
            report(
                total_count=candidate_count,
                candidate_count=candidate_count,
                processed_count=processed_count,
                error_count=error_count,
                message=f'Обработано {processed_count} из {candidate_count}; ошибок: {error_count}.',
            )

        result = ProductWordsSelectionResult(
            total=candidate_count,
            candidate_count=candidate_count,
            processed=processed_count,
            saved=saved_count,
            failed=error_count,
        )
        _check_stop(stop_event, 'FINISH')
        print(
            f'[PRODUCT_WORDS_SELECTION][FINISH][SUCCESS] Обработано: {processed_count}; '
            f'сохранено: {saved_count}; ошибок: {error_count}.', flush=True,
        )
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=processed_count,
            error_count=error_count,
            message='Отбор важных слов завершён.',
        )
        return result
    finally:
        engine.dispose()


__all__ = ['ProductWordsSelectionResult', 'ProductWordsSelectionStopped', 'run_product_words_selection']
