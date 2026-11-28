"""Генерация SEO-текста основной страницы категории по словам анализа релевантности."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from config.config import HEADERS, SITE_CONFIGS
from modules.openai_api import chat_completion_with_retries
from modules.openai_api.retry import OpenAIRequestCancelledError
from modules.relevance_analyzer.export import build_tlp_main_forms
from scenarios.relevance_from_serp import run_relevance_from_serp
from shared.page_content import _request_html, validate_public_url
from shared.prompt_templates import load_prompt_template, render_prompt_template
from shared.text_extraction import TextExtractionError, extract_between_markers

STEP_1_PROMPT = 'prompt_create_main_text_step_1.md'
STEP_2_PROMPT = 'prompt_create_main_text_step_2.md'
STEP_3_PROMPT = 'prompt_create_main_text_step_3.md'
MIN_ITERATION_DELAY_SECONDS = 2
MIN_INTERSECTION = 5
TOTAL_STAGES = 5


class CategoryTextMakerStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[CATEGORY_TEXT_MAKER][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise CategoryTextMakerStopped('Заполнение основного текста остановлено.')


def _sleep_between_iterations(stop_event: threading.Event | None, stage: str) -> None:
    """Выдерживает паузу между итерациями и прерывает её по сигналу остановки."""
    if stop_event is not None:
        if stop_event.wait(MIN_ITERATION_DELAY_SECONDS):
            _check_stop(stop_event, stage)
    else:
        time.sleep(MIN_ITERATION_DELAY_SECONDS)


@dataclass(frozen=True)
class CategoryTextResult:
    category_name: str
    analyzer_words: tuple[str, ...]
    prompt_result_step_1: str
    prompt_result_step_2: str
    answer: str


def _completion(prompt: str, *, model: str | None, temperature: float | None,
                max_tokens: int | None, provider_id: str | None,
                response_validator: Callable[[str], str] | None = None,
                stop_event: threading.Event | None = None) -> str:
    print(
        f'[CATEGORY_TEXT_MAKER][COMPLETION][START] Вызов chat_completion_with_retries; '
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
        raise CategoryTextMakerStopped('Заполнение основного текста остановлено во время повтора запроса.') from error
    _check_stop(stop_event, 'MODEL')
    if not isinstance(result, str):
        print(
            f'[CATEGORY_TEXT_MAKER][COMPLETION][FAILURE] Валидатор вернул не строку: '
            f'{type(result).__name__}.', flush=True,
        )
        raise TypeError('Валидатор ответа должен возвращать строку.')
    print(
        f'[CATEGORY_TEXT_MAKER][COMPLETION][SUCCESS] chat_completion_with_retries вернула '
        f'{len(result)} символов.', flush=True,
    )
    return result


def _extract_step_1(answer: str) -> str:
    print(
        f'[CATEGORY_TEXT_MAKER][STEP1_VALIDATE][START] Проверка ответа шага 1; '
        f'символов: {len(answer)}.', flush=True,
    )
    try:
        fragment = extract_between_markers(answer, '<h4 class="category_name">', '</ul>')
    except TextExtractionError as error:
        print(
            '[CATEGORY_TEXT_MAKER][STEP1_VALIDATE][FAILURE] Ответ шага 1 не соответствует '
            'формату HTML-блока.', flush=True,
        )
        raise ValueError(str(error)) from None
    print(
        f'[CATEGORY_TEXT_MAKER][STEP1_VALIDATE][SUCCESS] Фрагмент шага 1: {len(fragment)} символов.',
        flush=True,
    )
    return fragment


def _extract_step_2(answer: str) -> str:
    print(
        f'[CATEGORY_TEXT_MAKER][STEP2_VALIDATE][START] Проверка ответа шага 2; '
        f'символов: {len(answer)}.', flush=True,
    )
    try:
        fragment = extract_between_markers(answer, '<h5>', '</span>')
    except TextExtractionError as error:
        print(
            '[CATEGORY_TEXT_MAKER][STEP2_VALIDATE][FAILURE] Ответ шага 2 не соответствует '
            'формату HTML-блока.', flush=True,
        )
        raise ValueError(str(error)) from None
    print(
        f'[CATEGORY_TEXT_MAKER][STEP2_VALIDATE][SUCCESS] Фрагмент шага 2: {len(fragment)} символов.',
        flush=True,
    )
    return fragment


def _extract_step_3(answer: str) -> str:
    print(
        f'[CATEGORY_TEXT_MAKER][STEP3_VALIDATE][START] Проверка ответа шага 3; '
        f'символов: {len(answer)}.', flush=True,
    )
    try:
        fragment = extract_between_markers(answer, '<h2>', '>')
    except TextExtractionError as error:
        print(
            '[CATEGORY_TEXT_MAKER][STEP3_VALIDATE][FAILURE] Ответ шага 3 не соответствует '
            'формату HTML-текста.', flush=True,
        )
        raise ValueError(str(error)) from None
    print(
        f'[CATEGORY_TEXT_MAKER][STEP3_VALIDATE][SUCCESS] Фрагмент шага 3: {len(fragment)} символов.',
        flush=True,
    )
    return fragment


def _request_page(url: str) -> str:
    print('[CATEGORY_TEXT_MAKER][PAGE_REQUEST][START] Загрузка страницы с HEADERS.', flush=True)
    try:
        html = _request_html(validate_public_url(url), headers=HEADERS)
    except Exception as error:
        print(
            f'[CATEGORY_TEXT_MAKER][PAGE_REQUEST][FAILURE] Загрузка страницы завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    print(f'[CATEGORY_TEXT_MAKER][PAGE_REQUEST][SUCCESS] Получено {len(html)} символов HTML.', flush=True)
    return html


def _site_config(url: str) -> Mapping[str, str]:
    print('[CATEGORY_TEXT_MAKER][SITE_CONFIG][START] Подбор конфигурации по домену страницы.', flush=True)
    hostname = (urlsplit(url).hostname or '').casefold().removeprefix('www.')
    for site_profiles in SITE_CONFIGS.values():
        site_config = site_profiles.get('category_text_maker')
        if site_config is None:
            continue
        configured_domain = str(site_config['domain']).casefold()
        if hostname == configured_domain or hostname.endswith(f'.{configured_domain}'):
            print(
                f'[CATEGORY_TEXT_MAKER][SITE_CONFIG][SUCCESS] Выбран профиль для домена '
                f'{site_config["domain"]}.', flush=True,
            )
            return site_config
    print(
        f'[CATEGORY_TEXT_MAKER][SITE_CONFIG][FAILURE] Не задана конфигурация для домена '
        f'{hostname or "пустой"}.', flush=True,
    )
    raise ValueError('Для домена сайта не задана конфигурация сценария.')


def _ask(template_name: str, variables: Mapping[str, str], *, model: str | None,
         temperature: float | None, max_tokens: int | None, provider_id: str | None,
         response_validator: Callable[[str], str] | None = None,
         stop_event: threading.Event | None = None) -> str:
    print(f'[CATEGORY_TEXT_MAKER][PROMPT][START] Загрузка шаблона {template_name}.', flush=True)
    prompt = render_prompt_template(load_prompt_template(template_name), variables)
    print(
        f'[CATEGORY_TEXT_MAKER][PROMPT][SUCCESS] Подставлено переменных: {len(variables)}; '
        f'символов запроса: {len(prompt)}.', flush=True,
    )
    print(
        f'[CATEGORY_TEXT_MAKER][MODEL][START] _completion вызвана; поставщик={provider_id or "по умолчанию"}; '
        f'модель={model or "по умолчанию"}.', flush=True,
    )
    answer = _completion(prompt, model=model, temperature=temperature,
                         max_tokens=max_tokens, provider_id=provider_id,
                         response_validator=response_validator, stop_event=stop_event)
    print(
        f'[CATEGORY_TEXT_MAKER][MODEL][SUCCESS] _completion вернула проверенный текст: '
        f'{len(answer)} символов.', flush=True,
    )
    return answer


def run_category_text_maker(
    category_url: str,
    key_phrase: str,
    *,
    search_engine: str = 'yandex',
    location_code: int,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    provider_id: str | None = None,
    site_config: Mapping[str, str] | None = None,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> CategoryTextResult:
    """Создаёт основной текст категории; доступна для прямого вызова из Python.

    Универсальный движок не привязан к сайту: при вызове без ``site_config``
    профиль подбирается по домену из ``SITE_CONFIGS`` (раздел
    ``category_text_maker``), а проектный сценарий передаёт готовый профиль явно.
    """
    print('[CATEGORY_TEXT_MAKER][START][SUCCESS] Запуск сценария заполнения основного текста.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    category_url = validate_public_url(category_url)
    if not key_phrase.strip():
        raise ValueError('Укажи ключевую фразу.')
    if site_config is None:
        site_config = _site_config(category_url)
    print(
        f"[CATEGORY_TEXT_MAKER][CONFIG][SUCCESS] Используется профиль "
        f"{site_config['domain']} для обработки страницы.", flush=True,
    )

    # Этап 1. Загружаем страницу категории и получаем название категории.
    print('[CATEGORY_TEXT_MAKER][CATEGORY][START] Загрузка страницы категории.', flush=True)
    category_html = _request_page(category_url)
    _check_stop(stop_event, 'CATEGORY')
    category_document = BeautifulSoup(category_html, 'html.parser')
    category_title = category_document.select_one(str(site_config['category_name']))
    if category_title is None:
        print(
            '[CATEGORY_TEXT_MAKER][CATEGORY][FAILURE] На странице категории не найдено '
            'название категории.', flush=True,
        )
        raise ValueError('На странице категории не найдено название категории.')
    category_name = category_title.get_text(' ', strip=True)
    print(
        f'[CATEGORY_TEXT_MAKER][CATEGORY][SUCCESS] Название категории получено: '
        f'{len(category_name)} символов.', flush=True,
    )
    report(total_count=TOTAL_STAGES, candidate_count=TOTAL_STAGES, processed_count=1,
           error_count=0, message='Название категории получено.')

    _sleep_between_iterations(stop_event, 'RELEVANCE')

    # Этап 2. Анализ релевантности по ключевой фразе и отбор важных слов.
    print('[CATEGORY_TEXT_MAKER][RELEVANCE][START] Запуск анализа релевантности; ТОП 20.', flush=True)
    relevance = run_relevance_from_serp(
        {'link': category_url, 'phrase': key_phrase, 'separator': 3, 'conjunctions': False},
        search_engine=search_engine, location_code=location_code, top_n=20,
    )
    analyzer_words = tuple(
        str(row[0]) for row in build_tlp_main_forms(relevance)
        if int(str(row[5]).split(maxsplit=1)[0]) >= MIN_INTERSECTION
        and int(row[9]) >= 1
        and int(row[10]) == 0
    )
    if not analyzer_words:
        print(
            '[CATEGORY_TEXT_MAKER][RELEVANCE][FAILURE] Не найдены слова, подходящие '
            'под условия отбора.', flush=True,
        )
        raise ValueError('В анализе релевантности нет слов, подходящих под условия отбора.')
    print(
        f'[CATEGORY_TEXT_MAKER][RELEVANCE][SUCCESS] Отобрано слов: {len(analyzer_words)}.',
        flush=True,
    )
    report(total_count=TOTAL_STAGES, candidate_count=TOTAL_STAGES, processed_count=2,
           error_count=0, message=f'Отобрано слов: {len(analyzer_words)}.')

    _check_stop(stop_event, 'STEP1')
    print('[CATEGORY_TEXT_MAKER][STEP1][START] Заполнение шаблона шага 1 (структура текста).', flush=True)
    prompt_result_step_1 = _ask(
        STEP_1_PROMPT,
        {'category_name': category_name},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        response_validator=_extract_step_1, stop_event=stop_event,
    )
    print(
        f'[CATEGORY_TEXT_MAKER][STEP1][SUCCESS] Конструкция шага 1: {len(prompt_result_step_1)} символов.',
        flush=True,
    )
    report(total_count=TOTAL_STAGES, candidate_count=TOTAL_STAGES, processed_count=3,
           error_count=0, message='Структура текста подготовлена.')

    _sleep_between_iterations(stop_event, 'STEP2')

    _check_stop(stop_event, 'STEP2')
    print('[CATEGORY_TEXT_MAKER][STEP2][START] Заполнение шаблона шага 2 (важные слова).', flush=True)
    prompt_result_step_2 = _ask(
        STEP_2_PROMPT,
        {'category_name': category_name, 'analyzer_words_list': ', '.join(analyzer_words)},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        response_validator=_extract_step_2, stop_event=stop_event,
    )
    print(
        f'[CATEGORY_TEXT_MAKER][STEP2][SUCCESS] Конструкция шага 2: {len(prompt_result_step_2)} символов.',
        flush=True,
    )
    report(total_count=TOTAL_STAGES, candidate_count=TOTAL_STAGES, processed_count=4,
           error_count=0, message='Важные слова отобраны.')

    _sleep_between_iterations(stop_event, 'STEP3')

    _check_stop(stop_event, 'STEP3')
    print('[CATEGORY_TEXT_MAKER][STEP3][START] Заполнение шаблона шага 3 (итоговый текст).', flush=True)
    answer = _ask(
        STEP_3_PROMPT,
        {'prompt_result_step_1': prompt_result_step_1, 'prompt_result_step_2': prompt_result_step_2},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        response_validator=_extract_step_3, stop_event=stop_event,
    )
    print(
        f'[CATEGORY_TEXT_MAKER][STEP3][SUCCESS] Итоговый текст: {len(answer)} символов.',
        flush=True,
    )
    print('[CATEGORY_TEXT_MAKER][FINISH][SUCCESS] CategoryTextResult возвращён вызывающему коду.', flush=True)
    report(total_count=TOTAL_STAGES, candidate_count=TOTAL_STAGES, processed_count=TOTAL_STAGES,
           error_count=0, message='Основной текст подготовлен.')
    return CategoryTextResult(category_name, analyzer_words, prompt_result_step_1, prompt_result_step_2, answer)


__all__ = ['CategoryTextMakerStopped', 'CategoryTextResult', 'run_category_text_maker']
