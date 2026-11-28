"""Сбор данных категории и генерация SEO-анонсов товаров."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from config.config import HEADERS, SITE_CONFIGS
from modules.openai_api import chat_completion_with_retries
from modules.openai_api.retry import OpenAIRequestCancelledError
from modules.relevance_analyzer.export import build_tlp_main_forms
from scenarios.product_anons_maker.get_product_id import get_product_id
from scenarios.relevance_from_serp import run_relevance_from_serp
from shared.page_content import _request_html, validate_public_url
from shared.prompt_templates import load_prompt_template, render_prompt_template

SPECIFICATIONS_PROMPT = 'prompt_get_product specifications_6.md'
STRUCTURE_PROMPT = 'prompt_create_facts_products_step_1.md'
IMPORTANT_WORDS_PROMPT = 'prompt_create_facts_products_step_2.md'
FINAL_PROMPT = 'prompt_create_facts_products_step_3.md'
MIN_ITERATION_DELAY_SECONDS = 2


class ProductAnonsMakerStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[PRODUCT_ANONS_MAKER][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise ProductAnonsMakerStopped('Заполнение анонсов остановлено.')


@dataclass(frozen=True)
class ProductAnonsResult:
    category_name: str
    specifications: dict[str, dict[str, str]]
    structure: str
    important_words: str
    answer: str


def _completion(prompt: str, *, model: str | None, temperature: float | None,
                max_tokens: int | None, provider_id: str | None,
                response_validator: Callable[[str], str] | None = None,
                stop_event: threading.Event | None = None) -> str:
    print(
        f'[PRODUCT_ANONS_MAKER][COMPLETION][START] Вызов chat_completion_with_retries; '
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
        raise ProductAnonsMakerStopped('Заполнение анонсов остановлено во время повтора запроса.') from error
    _check_stop(stop_event, 'MODEL')
    if not isinstance(result, str):
        print(
            f'[PRODUCT_ANONS_MAKER][COMPLETION][FAILURE] Валидатор вернул не строку: '
            f'{type(result).__name__}.', flush=True,
        )
        raise TypeError('Валидатор ответа должен возвращать строку.')
    print(
        f'[PRODUCT_ANONS_MAKER][COMPLETION][SUCCESS] chat_completion_with_retries вернула '
        f'{len(result)} символов.', flush=True,
    )
    return result


def _extract_specs_answer(answer: str, product_name: str, product_id: str) -> str:
    print(
        f'[PRODUCT_ANONS_MAKER][SPECS_VALIDATE][START] Проверка формата характеристик; '
        f'символов ответа: {len(answer)}.', flush=True,
    )
    start = answer.find('<h4 class="product_name">')
    end = answer.rfind('</ul>')
    if start < 0 or end < start:
        print(
            '[PRODUCT_ANONS_MAKER][SPECS_VALIDATE][FAILURE] Ответ модели не содержит '
            'HTML-блоков характеристик.', flush=True,
        )
        raise ValueError('Ответ модели не соответствует формату характеристик товара.')
    fragment = answer[start:end + len('</ul>')].strip()
    document = BeautifulSoup(fragment, 'html.parser')
    heading = document.select_one('h4.product_name')
    id_element = document.select_one('span.product_id')
    description = document.select_one('ul.product_desc')
    if (heading is None or id_element is None or description is None
            or heading.get_text(' ', strip=True) != product_name
            or id_element.get_text(' ', strip=True) != product_id):
        print(
            '[PRODUCT_ANONS_MAKER][SPECS_VALIDATE][FAILURE] Ответ модели не содержит '
            'ожидаемые название, ID и список характеристик.', flush=True,
        )
        raise ValueError('Ответ модели не содержит ожидаемое название, ID и формат характеристик товара.')
    print(
        f'[PRODUCT_ANONS_MAKER][SPECS_VALIDATE][SUCCESS] Формат характеристик подтверждён; '
        f'длина фрагмента: {len(fragment)} символов.', flush=True,
    )
    return fragment


def _validate_final_answer(answer: str, products: Mapping[str, dict[str, str]]) -> str:
    """Оставляет только HTML-блоки ожидаемых товаров."""
    print(
        f'[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][START] Проверка итогового HTML; '
        f'ожидаемых товаров: {len(products)}; символов ответа: {len(answer)}.', flush=True,
    )
    start = answer.find('<h4 class="product_name">')
    end = answer.rfind('</ul>')
    if start < 0 or end < start:
        print(
            '[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][FAILURE] Итоговый ответ не содержит '
            'HTML-блоков товаров.', flush=True,
        )
        raise ValueError('Итоговый ответ модели не содержит HTML-блоков товаров.')

    document = BeautifulSoup(answer[start:end + len('</ul>')], 'html.parser')
    expected = {
        (item['product_name'], item['product_id'])
        for item in products.values()
    }
    found: set[tuple[str, str]] = set()
    result_blocks: list[str] = []
    for heading in document.select('h4.product_name'):
        id_element = heading.find_next_sibling('span')
        description_list = id_element.find_next_sibling('ul') if id_element else None
        if (id_element is None or 'product_id' not in id_element.get('class', [])
                or description_list is None or 'product_desc' not in description_list.get('class', [])):
            print(
                '[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][FAILURE] Найден товарный блок '
                'неправильного формата.', flush=True,
            )
            raise ValueError('Итоговый ответ содержит товарный блок неправильного формата.')
        product = (heading.get_text(' ', strip=True), id_element.get_text(' ', strip=True))
        if product not in expected or product in found:
            print(
                '[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][FAILURE] Найден неизвестный или '
                'повторяющийся товар.', flush=True,
            )
            raise ValueError('Итоговый ответ содержит неизвестный или повторяющийся товар.')
        if not description_list.select('li'):
            print(
                '[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][FAILURE] У товара отсутствуют '
                'пункты описания.', flush=True,
            )
            raise ValueError('В итоговом ответе у товара отсутствуют пункты описания.')
        found.add(product)
        result_blocks.append(f'{heading}\n{id_element}\n{description_list}')

    if found != expected:
        print(
            '[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][FAILURE] Итоговый ответ не содержит '
            'описания для каждого подготовленного товара.', flush=True,
        )
        raise ValueError('Итоговый ответ не содержит описания для каждого подготовленного товара.')
    print(
        f'[PRODUCT_ANONS_MAKER][FINAL_VALIDATE][SUCCESS] Итоговый HTML подтверждён; '
        f'блоков товаров: {len(result_blocks)}.', flush=True,
    )
    return '\n\n'.join(result_blocks)


def _request_page(url: str) -> str:
    print('[PRODUCT_ANONS_MAKER][PAGE_REQUEST][START] _request_page вызвана с HEADERS.', flush=True)
    try:
        html = _request_html(validate_public_url(url), headers=HEADERS)
    except Exception as error:
        print(
            f'[PRODUCT_ANONS_MAKER][PAGE_REQUEST][FAILURE] Загрузка страницы завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    print(f'[PRODUCT_ANONS_MAKER][PAGE_REQUEST][SUCCESS] _request_html вернула {len(html)} символов HTML.', flush=True)
    return html


def _site_config(url: str) -> Mapping[str, str]:
    print('[PRODUCT_ANONS_MAKER][SITE_CONFIG][START] Подбор конфигурации по домену страницы.', flush=True)
    hostname = (urlsplit(url).hostname or '').casefold().removeprefix('www.')
    for site_profiles in SITE_CONFIGS.values():
        site_config = site_profiles.get('product_anons_maker')
        if site_config is None:
            continue
        configured_domain = str(site_config['domain']).casefold()
        if hostname == configured_domain or hostname.endswith(f'.{configured_domain}'):
            print(
                f'[PRODUCT_ANONS_MAKER][SITE_CONFIG][SUCCESS] Выбран профиль для домена '
                f'{site_config["domain"]}.', flush=True,
            )
            return site_config
    print(
        f'[PRODUCT_ANONS_MAKER][SITE_CONFIG][FAILURE] Не задана конфигурация для домена '
        f'{hostname or "пустой"}.', flush=True,
    )
    raise ValueError('Для домена сайта не задана конфигурация сценария.')


def _ask(template_name: str, variables: Mapping[str, str], *, model: str | None,
         temperature: float | None, max_tokens: int | None, provider_id: str | None,
         response_validator: Callable[[str], str] | None = None,
         stop_event: threading.Event | None = None) -> str:
    print(f'[PRODUCT_ANONS_MAKER][PROMPT][START] Загрузка шаблона {template_name}.', flush=True)
    prompt = render_prompt_template(load_prompt_template(template_name), variables)
    print(
        f'[PRODUCT_ANONS_MAKER][PROMPT][SUCCESS] Подставлено переменных: {len(variables)}; '
        f'символов запроса: {len(prompt)}.', flush=True,
    )
    print(
        f'[PRODUCT_ANONS_MAKER][MODEL][START] _completion вызвана; поставщик={provider_id or "по умолчанию"}; '
        f'модель={model or "по умолчанию"}.', flush=True,
    )
    answer = _completion(prompt, model=model, temperature=temperature,
                         max_tokens=max_tokens, provider_id=provider_id,
                         response_validator=response_validator, stop_event=stop_event)
    print(
        f'[PRODUCT_ANONS_MAKER][MODEL][SUCCESS] _completion вернула проверенный текст: '
        f'{len(answer)} символов.', flush=True,
    )
    return answer


def run_product_anons_maker(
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
) -> ProductAnonsResult:
    """Создаёт анонсы товаров категории; функция доступна для прямого вызова из Python.

    Универсальный движок не привязан к конкретному сайту: при вызове без
    ``site_config`` профиль подбирается по домену из ``SITE_CONFIGS``
    (раздел ``product_anons_maker``), а проектный сценарий может передать
    готовый профиль явно.
    """
    print('[PRODUCT_ANONS_MAKER][START][SUCCESS] Запуск сценария заполнения анонсов.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    category_url = validate_public_url(category_url)
    if not key_phrase.strip():
        raise ValueError('Укажи ключевую фразу.')
    if site_config is None:
        site_config = _site_config(category_url)
    print(
        f"[PRODUCT_ANONS_MAKER][CONFIG][SUCCESS] Используется профиль "
        f"{site_config['domain']} для обработки страницы.", flush=True,
    )

    # Загружаем страницу категории один раз: имя категории требуется для шага 6,
    # а список карточек разбираем ниже, после анализа релевантности.
    print('[PRODUCT_ANONS_MAKER][CATEGORY][START] Загрузка страницы категории.', flush=True)
    category_html = _request_page(category_url)
    _check_stop(stop_event, 'CATEGORY')
    print(f'[PRODUCT_ANONS_MAKER][CATEGORY][SUCCESS] Получен HTML категории: {len(category_html)} символов.', flush=True)
    category_document = BeautifulSoup(category_html, 'html.parser')
    category_title = category_document.select_one(str(site_config['category_name']))
    if category_title is None:
        print(
            '[PRODUCT_ANONS_MAKER][CATEGORY][FAILURE] На странице категории не найдено '
            'название категории.', flush=True,
        )
        raise ValueError('На странице категории не найдено название категории.')
    category_name = category_title.get_text(' ', strip=True)
    print(
        f'[PRODUCT_ANONS_MAKER][CATEGORY][SUCCESS] Название категории получено: '
        f'{len(category_name)} символов.', flush=True,
    )

    # Этап 6. Анализ релевантности по ключевой фразе с тремя попытками, отбор
    # слов с пересечением не менее пяти сайтов и получение важных слов.
    print('[PRODUCT_ANONS_MAKER][RELEVANCE][START] Запуск анализа релевантности; попыток: 3.', flush=True)
    words: list[str] = []
    last_relevance_error: Exception | None = None
    for attempt in range(1, 4):
        _check_stop(stop_event, 'RELEVANCE')
        print(
            f'[PRODUCT_ANONS_MAKER][RELEVANCE][ATTEMPT] Попытка {attempt}/3: '
            'запрос выдачи и отбор слов.', flush=True,
        )
        try:
            relevance = run_relevance_from_serp(
                {'link': category_url, 'phrase': key_phrase, 'separator': 3, 'conjunctions': False},
                search_engine=search_engine, location_code=location_code, top_n=20,
            )
            words = [str(row[0]) for row in build_tlp_main_forms(relevance)
                     if int(str(row[5]).split(maxsplit=1)[0]) >= 5]
        except Exception as error:
            last_relevance_error = error
            print(
                f'[PRODUCT_ANONS_MAKER][RELEVANCE][RETRY] Попытка {attempt}/3 завершилась '
                f'ошибкой {type(error).__name__}.', flush=True,
            )
        if words:
            break
        if attempt < 3:
            time.sleep(MIN_ITERATION_DELAY_SECONDS * attempt)
    if not words:
        print(
            '[PRODUCT_ANONS_MAKER][RELEVANCE][FAILURE] За 3 попытки не получены слова '
            'с пересечением не менее пяти сайтов.', flush=True,
        )
        if last_relevance_error is not None:
            raise last_relevance_error
        raise ValueError('В анализе релевантности нет слов с пересечением не менее пяти сайтов.')
    print(
        f'[PRODUCT_ANONS_MAKER][RELEVANCE][SUCCESS] Получены слова с пересечением не менее 5: '
        f'{len(words)}.', flush=True,
    )

    _check_stop(stop_event, 'IMPORTANT_WORDS')
    print('[PRODUCT_ANONS_MAKER][IMPORTANT_WORDS][START] Передача отобранных слов в шаблон шага 2.', flush=True)
    important_words = _ask(
        IMPORTANT_WORDS_PROMPT,
        {'category_name': category_name, 'words_list': ', '.join(words)},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        stop_event=stop_event,
    )
    print(
        f'[PRODUCT_ANONS_MAKER][IMPORTANT_WORDS][SUCCESS] Получен список важных слов: '
        f'{len(important_words)} символов.', flush=True,
    )

    # Этап 1. Читаем первый настроенный список и сохраняем карточки вместе с
    # собственным описанием, чтобы отсутствующие поля не смещали данные.
    print('[PRODUCT_ANONS_MAKER][PRODUCTS][START] Разбор списка карточек категории.', flush=True)
    product_list = category_document.select_one(str(site_config['products_list']))
    if product_list is None:
        print(
            '[PRODUCT_ANONS_MAKER][PRODUCTS][FAILURE] На странице категории не найден '
            'список товаров.', flush=True,
        )
        raise ValueError('На странице категории не найден список товаров.')
    all_products: dict[str, dict[str, str]] = {}

    product_cards = product_list.select(str(site_config['product_card']))
    print(
        f'[PRODUCT_ANONS_MAKER][CATEGORY][INFO] Сработали селекторы category_name, products_list, '
        f'product_card, product_url и product_desc; карточек найдено: {len(product_cards)}.', flush=True,
    )
    skipped_cards = 0
    for card_index, card_container in enumerate(product_cards, start=1):
        link_element = card_container.select_one(str(site_config['product_url']))
        if link_element is None:
            skipped_cards += 1
            print(f'[PRODUCT_ANONS_MAKER][CATEGORY_PRODUCT][SKIPPED] Карточка {card_index}/{len(product_cards)}: селектор product_url не найден.', flush=True)
            continue
        if not link_element.get('href'):
            skipped_cards += 1
            print(f'[PRODUCT_ANONS_MAKER][CATEGORY_PRODUCT][SKIPPED] Карточка {card_index}/{len(product_cards)}: отсутствует href.', flush=True)
            continue
        product_url = validate_public_url(urljoin(category_url, link_element['href']))
        description_element = card_container.select_one(str(site_config['product_desc']))
        description = description_element.get_text(' ', strip=True) if description_element else ''
        product_name = (
            link_element.get('title', '').strip()
            or link_element.get_text(' ', strip=True)
            or (link_element.select_one('img[alt]') or {}).get('alt', '').strip()
        )
        if not product_name.strip():
            skipped_cards += 1
            print(f'[PRODUCT_ANONS_MAKER][CATEGORY_PRODUCT][SKIPPED] Карточка {card_index}/{len(product_cards)}: название пустое.', flush=True)
            continue
        all_products[product_url] = {
            'product_url': product_url,
            'product_name': product_name,
            'product_desc': description,
        }
        description_length = len(re.sub(r'\s+', '', description))
        print(
            f'[PRODUCT_ANONS_MAKER][CATEGORY_PRODUCT][SUCCESS] Карточка {card_index}/{len(product_cards)}: '
            f'product_url, product_name и product_desc записаны в all_products; '
            f'длина описания без пробелов: {description_length}.', flush=True,
        )

    if not all_products:
        print(
            '[PRODUCT_ANONS_MAKER][CATEGORY][FAILURE] В категории не найдены карточки товаров.',
            flush=True,
        )
        raise ValueError('В категории не найдены карточки товаров.')
    print(
        f'[PRODUCT_ANONS_MAKER][CATEGORY][SUCCESS] В all_products записано товаров: {len(all_products)}; '
        f'карточек пропущено: {skipped_cards}.', flush=True,
    )
    report(total_count=len(all_products), candidate_count=len(all_products), processed_count=0,
           error_count=0, message=f'В категории найдено товаров: {len(all_products)}.')
    print('[PRODUCT_ANONS_MAKER][FILTER][START] Отбор отсутствующих и коротких описаний (<120 символов без пробелов).', flush=True)
    empty_anonses = {
        url: details.copy() for url, details in all_products.items()
        if len(re.sub(r'\s+', '', details['product_desc'])) < 120
    }
    if not empty_anonses:
        print(
            '[PRODUCT_ANONS_MAKER][FILTER][FAILURE] У всех товаров уже есть описание '
            'длиной не менее 120 символов.', flush=True,
        )
        raise ValueError('У всех товаров уже есть описание длиной не менее 120 символов.')
    print(f'[PRODUCT_ANONS_MAKER][FILTER][SUCCESS] Отобрано товаров для заполнения: {len(empty_anonses)}.', flush=True)
    report(total_count=len(empty_anonses), candidate_count=len(empty_anonses), processed_count=0,
           error_count=0, message=f'Отобрано товаров для заполнения: {len(empty_anonses)}.')

    # Этап 2. Для каждого короткого анонса загружаем страницу товара, извлекаем
    # поля и ID, затем сохраняем валидированную спецификацию в обоих словарях.
    specifications: dict[str, dict[str, str]] = {}
    for index, (product_url, details) in enumerate(empty_anonses.items()):
        _check_stop(stop_event, 'SPECIFICATIONS')
        if index:
            if stop_event is not None:
                if stop_event.wait(MIN_ITERATION_DELAY_SECONDS):
                    _check_stop(stop_event, 'SPECIFICATIONS')
            else:
                time.sleep(MIN_ITERATION_DELAY_SECONDS)
        print(
            f'[PRODUCT_ANONS_MAKER][PRODUCT][START] Товар {index + 1}/{len(empty_anonses)}: '
            f'запрос страницы и извлечение product_name, product_content, product_id.', flush=True,
        )
        product_html = _request_page(product_url)
        _check_stop(stop_event, 'PRODUCT')
        product_document = BeautifulSoup(product_html, 'html.parser')
        name_element = product_document.select_one(str(site_config['product_name']))
        content_element = product_document.select_one(str(site_config['product_content']))
        if content_element is None or name_element is None:
            print(
                f'[PRODUCT_ANONS_MAKER][PRODUCT][FAILURE] На странице товара {index + 1} '
                'не найдены описание или название.', flush=True,
            )
            raise ValueError(f'На странице товара {index + 1} не найдены описание или название.')
        product_content = str(content_element)
        product_name = name_element.get_text(' ', strip=True)
        try:
            product_id = get_product_id(product_url, product_content)
        except Exception as error:
            print(
                f'[PRODUCT_ANONS_MAKER][PRODUCT_ID][FAILURE] get_product_id завершилась с ошибкой '
                f'{type(error).__name__} для товара {index + 1}/{len(empty_anonses)}.', flush=True,
            )
            raise
        print(f'[PRODUCT_ANONS_MAKER][PRODUCT_ID][SUCCESS] get_product_id извлекла ID для товара {index + 1}.', flush=True)
        print(
            f'[PRODUCT_ANONS_MAKER][PRODUCT][SUCCESS] Товар {index + 1}/{len(empty_anonses)}: '
            f'получены product_name ({len(product_name)} символов), product_id и product_content '
            f'({len(product_content)} символов); get_product_id завершилась.', flush=True,
        )
        _check_stop(stop_event, 'SPECIFICATIONS')
        answer = _ask(
            SPECIFICATIONS_PROMPT,
            {'product_name': product_name, 'product_id': product_id, 'product_html': product_content},
            model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
            response_validator=lambda text: _extract_specs_answer(text, product_name, product_id),
            stop_event=stop_event,
        )
        specification = answer
        specifications[product_url] = {
            'product_name': product_name, 'product_id': product_id,
            'specifications': specification,
        }
        details['product_name'] = product_name
        details['product_id'] = product_id
        details['product_content'] = product_content
        details['specifications'] = specification
        print(
            f'[PRODUCT_ANONS_MAKER][SPECIFICATIONS][SUCCESS] Спецификация записана в empty_anonses и '
            f'specifications по ключу product_url; обработано {index + 1}/{len(empty_anonses)}.',
            flush=True,
        )
        report(total_count=len(empty_anonses), candidate_count=len(empty_anonses),
               processed_count=index + 1, error_count=0,
               message=f'Подготовлены характеристики: {index + 1}/{len(empty_anonses)}.')

    # Этап 3. Строим структуру описаний для всех товаров категории.
    _check_stop(stop_event, 'STRUCTURE')
    print('[PRODUCT_ANONS_MAKER][STRUCTURE][START] Подготовка списка названий всех товаров и вызов _ask.', flush=True)
    structure = _ask(
        STRUCTURE_PROMPT,
        {'category_name': category_name, 'products_list': '\n'.join(item['product_name'] for item in all_products.values())},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        stop_event=stop_event,
    )
    print(f'[PRODUCT_ANONS_MAKER][STRUCTURE][SUCCESS] _ask вернула структуру: {len(structure)} символов.', flush=True)
    report(total_count=len(empty_anonses), candidate_count=len(empty_anonses),
           processed_count=len(empty_anonses), error_count=0,
           message='Структура характеристик подготовлена; запускается сборка финального HTML.')

    product_specs = '\n\n'.join(item['specifications'] for item in empty_anonses.values())
    print(
        f'[PRODUCT_ANONS_MAKER][SPECS_JOIN][SUCCESS] Собраны спецификации '
        f'{len(empty_anonses)} товаров ({len(product_specs)} символов).', flush=True,
    )
    _check_stop(stop_event, 'FINAL')
    print('[PRODUCT_ANONS_MAKER][FINAL][START] Вызов финального шаблона с характеристиками, структурой и словами.', flush=True)
    answer = _ask(
        FINAL_PROMPT,
        {'category_name': category_name, 'products_list': product_specs,
         'structure': structure, 'important_words': important_words},
        model=model, temperature=temperature, max_tokens=max_tokens, provider_id=provider_id,
        response_validator=lambda text: _validate_final_answer(text, empty_anonses),
        stop_event=stop_event,
    )
    print(
        f'[PRODUCT_ANONS_MAKER][FINAL][SUCCESS] Подготовлены анонсы: {len(empty_anonses)}.',
        flush=True,
    )
    print('[PRODUCT_ANONS_MAKER][FINISH][SUCCESS] ProductAnonsResult возвращён вызывающему коду.', flush=True)
    report(total_count=len(empty_anonses), candidate_count=len(empty_anonses),
           processed_count=len(empty_anonses), error_count=0,
           message=f'Подготовлены анонсы для {len(empty_anonses)} товаров.')
    return ProductAnonsResult(category_name, specifications, structure, important_words, answer)


__all__ = ['ProductAnonsResult', 'get_product_id', 'run_product_anons_maker']
