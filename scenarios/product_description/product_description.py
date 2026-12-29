"""Универсальный сценарий «Генерация описания».

Сценарий выбирает товары со статусом ``description_status = 'target'``,
непустым и корректным ``select_imp_words`` и пустым ``new_description``,
подставляет ссылку, название, комплектацию, характеристики и отобранные слова
в общий промпт и просит нейросеть сгенерировать HTML-описание. Ответ должен
точно начинаться с ``<article class="lsd-wrap">`` и заканчиваться ``</article>``;
валидный HTML сохраняется в ``new_description``.

Движок не привязан к сайту: профиль передаётся через ``site_config``. Повторы
невалидного ответа выполняет общий инструмент ``chat_completion_with_retries``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from modules.openai_api import CompletionOptions, get_completion_preset
from modules.openai_api.retry import OpenAIRequestCancelledError
from shared.parallel_tasks import iter_parallel_tasks
from shared.prompt_templates import load_prompt_template, render_prompt_template
from shared.site_db import (
    fetch_description_candidates,
    site_database_engine,
    update_description,
)

DESCRIPTION_PROMPT = 'prompt_for_medical_templates_5k.md'
MIN_ITERATION_DELAY_SECONDS = 2
MAX_WORKERS = 5
DEFAULT_WORKERS = 5


class ProductDescriptionStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class ProductDescriptionResult:
    """Сводка генерации описаний."""

    total: int
    candidate_count: int
    processed: int
    saved: int
    failed: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[PRODUCT_DESCRIPTION][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise ProductDescriptionStopped('Генерация описания остановлена.')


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


def _clean_description_answer(answer: object) -> str:
    """Валидатор ответа: только HTML-описание с обёрткой ``lsd-wrap``."""
    print(
        f'[PRODUCT_DESCRIPTION][DESC_VALIDATE][START] Проверка ответа модели; '
        f'символов: {len(answer) if isinstance(answer, str) else 0}.', flush=True,
    )
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError('Ответ модели пуст.')
    cleaned = answer.strip()
    if not cleaned.startswith('<article class="lsd-wrap">'):
        raise ValueError('Ответ должен начинаться с <article class="lsd-wrap">.')
    if not cleaned.endswith('</article>'):
        raise ValueError('Ответ должен заканчиваться </article>.')
    print(
        f'[PRODUCT_DESCRIPTION][DESC_VALIDATE][SUCCESS] HTML-описание принято: '
        f'{len(cleaned)} символов.', flush=True,
    )
    return cleaned


def _render_product_prompt(
    template: str,
    row: Mapping[str, object],
    words: list[str],
    contact_email: str,
) -> str:
    """Подставляет данные товара и убирает заголовки отсутствующих полей."""
    package = row['package'] if isinstance(row['package'], str) else ''
    specifications = row['specifications'] if isinstance(row['specifications'], str) else ''
    rendered_template = template.replace(
        '{{Комплектация товара:}}', 'Комплектация товара:' if package.strip() else ''
    ).replace(
        '{{Характеристики товара:}}',
        'Характеристики товара:' if specifications.strip() else '',
    )
    return render_prompt_template(rendered_template, {
        'link': str(row['url']).strip(),
        'name': str(row['product_name']).strip(),
        'configuration': package,
        'characteristic': specifications,
        'words_list': ', '.join(words),
        'contact_email': contact_email,
    })


def run_product_description(
    site_config: Mapping[str, object] | None = None,
    *,
    provider_id: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    completion: CompletionOptions | None = None,
    worker_count: int = DEFAULT_WORKERS,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductDescriptionResult:
    """Генерирует HTML-описания товаров и сохраняет их в базу сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    Настройки нейросети передаются готовым ``completion`` или берутся из
    пресета ``product_description``; отдельные параметры ``provider_id``,
    ``model``, ``temperature`` и ``max_tokens`` переопределяют пресет для
    обратной совместимости. Товары обрабатываются параллельно (до ``MAX_WORKERS``).
    """
    print('[PRODUCT_DESCRIPTION][START][SUCCESS] Запуск генерации описаний.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if site_config is None:
        raise ValueError('Для генерации описания требуется конфигурация сайта.')
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f'Количество потоков должно быть от 1 до {MAX_WORKERS}.')
    completion = (completion or get_completion_preset('product_description')).merged(
        provider_id=provider_id,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    cancellation = stop_event or threading.Event()

    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    contact_email = str(site_config.get('contact_email', '') or '').strip()
    print(
        f'[PRODUCT_DESCRIPTION][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    engine = site_database_engine(site_config, 'PRODUCT_DESCRIPTION')
    try:
        template = load_prompt_template(DESCRIPTION_PROMPT)
        with engine.connect() as connection:
            candidates = fetch_description_candidates(connection, products_table)

        candidates = [
            row for row in candidates
            if len(_parse_word_list(row['select_imp_words'])) > 0
            and isinstance(row['url'], str) and row['url'].strip()
            and isinstance(row['product_name'], str) and row['product_name'].strip()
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
            f'[PRODUCT_DESCRIPTION][TOTAL][INFO] Подходящих товаров: {candidate_count}.',
            flush=True,
        )
        if candidate_count == 0:
            print('[PRODUCT_DESCRIPTION][FINISH][SUCCESS] Генерация не требуется.', flush=True)
            return ProductDescriptionResult(
                total=0, candidate_count=0, processed=0, saved=0, failed=0,
            )

        def generate_for_product(
            item: tuple[int, Mapping[str, object]],
        ) -> tuple[str, str]:
            """Генерирует HTML-описание для одного товара (в воркере)."""
            index, row = item
            _check_stop(cancellation, 'PRODUCT')
            url = str(row['url']).strip()
            print(
                f'[PRODUCT_DESCRIPTION][PRODUCT][START] Товар {index}/{candidate_count}; '
                f'url={url}.', flush=True,
            )
            words = _parse_word_list(row['select_imp_words'])
            prompt = _render_product_prompt(template, row, words, contact_email)
            try:
                html = completion.run(
                    [{'role': 'user', 'content': prompt}],
                    response_validator=_clean_description_answer,
                    stop_event=cancellation,
                )
            except OpenAIRequestCancelledError as error:
                raise ProductDescriptionStopped(
                    'Генерация описания остановлена во время повтора запроса.',
                ) from error
            return url, html

        for task_result in iter_parallel_tasks(
            enumerate(candidates, start=1),
            worker_count,
            generate_for_product,
            stop_event=cancellation,
            worker_delay_seconds=MIN_ITERATION_DELAY_SECONDS,
            thread_name_prefix='lorshop-description',
        ):
            index, row = task_result.item
            if isinstance(task_result.error, ProductDescriptionStopped):
                raise task_result.error
            if task_result.error is not None:
                error_count += 1
                print(
                    f'[PRODUCT_DESCRIPTION][PRODUCT][FAILURE] Товар {index}/{candidate_count}; '
                    f'url={str(row["url"]).strip()}; ошибка: {type(task_result.error).__name__}.',
                    flush=True,
                )
            else:
                url, html = task_result.value
                with engine.begin() as connection:
                    update_description(connection, products_table, url, html)
                saved_count += 1
                print(
                    f'[PRODUCT_DESCRIPTION][PRODUCT][SUCCESS] Товар {index}/{candidate_count}; '
                    f'url={url}; описаний сохранено.', flush=True,
                )

            processed_count += 1
            report(
                total_count=candidate_count,
                candidate_count=candidate_count,
                processed_count=processed_count,
                error_count=error_count,
                message=f'Обработано {processed_count} из {candidate_count}; ошибок: {error_count}.',
            )

        result = ProductDescriptionResult(
            total=candidate_count,
            candidate_count=candidate_count,
            processed=processed_count,
            saved=saved_count,
            failed=error_count,
        )
        _check_stop(stop_event, 'FINISH')
        print(
            f'[PRODUCT_DESCRIPTION][FINISH][SUCCESS] Обработано: {processed_count}; '
            f'сохранено: {saved_count}; ошибок: {error_count}.', flush=True,
        )
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=processed_count,
            error_count=error_count,
            message='Генерация описаний завершена.',
        )
        return result
    finally:
        engine.dispose()


__all__ = ['ProductDescriptionResult', 'ProductDescriptionStopped', 'run_product_description']
