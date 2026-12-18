"""Универсальный сценарий «Получение данных со страницы».

Сценарий читает продуктовые ссылки из таблицы ``products_table`` выделенной
базы сайта, загружает страницу каждого товара, извлекает название, артикул,
цену, описание, характеристики, комплектацию и рекомендуемые товары, после
чего сохраняет собранные поля в те же строки таблицы.

Обрабатываются только товары с пустым ``product_id``, чтобы повторный прогон
не перезаписывал данные уже разобранных страниц.

Движок не привязан к конкретному сайту: профиль передаётся через
``site_config``, где указаны имя базы, таблица товаров и CSS-селекторы
извлечения полей. Вкладки описания/характеристик/комплектации сопоставляются
по тексту заголовка вкладки; содержимое сохраняется как HTML, а при его
отсутствии — как простой текст.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from bs4 import BeautifulSoup
from soupsieve import SelectorSyntaxError

from config.config import HEADERS
from shared.page_content import (
    PageFetchError,
    PageInputError,
    _request_html,
    validate_public_url,
)
from shared.site_db import fetch_unparsed_product_urls, site_database_engine, update_product_data

MIN_ITERATION_DELAY_SECONDS = 2

# Сопоставление заголовков вкладок с сохраняемыми полями: маркер в названии
# вкладки (в нижнем регистре) указывает, в какую колонку писать содержимое.
TAB_FIELD_RULES = (
    ('description', 'описан'),
    ('specifications', 'характерист'),
    ('package', 'комплект'),
)


class ProductPageParserStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class ProductPageParserResult:
    """Сводка обработки страниц товаров."""

    total: int
    processed: int
    saved: int
    failed: int


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[PRODUCT_PAGE_PARSER][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise ProductPageParserStopped('Получение данных остановлено.')


def _sleep_between_iterations(stop_event: threading.Event | None, stage: str) -> None:
    """Выдерживает паузу между страницами и прерывает её по сигналу остановки."""
    if stop_event is not None:
        if stop_event.wait(MIN_ITERATION_DELAY_SECONDS):
            _check_stop(stop_event, stage)
    else:
        time.sleep(MIN_ITERATION_DELAY_SECONDS)


def _request_page(url: str) -> str:
    """Загружает HTML страницы товара с общими заголовками проекта."""
    print('[PRODUCT_PAGE_PARSER][PAGE_REQUEST][START] Загрузка страницы с HEADERS.', flush=True)
    try:
        html = _request_html(validate_public_url(url), headers=HEADERS)
    except (PageFetchError, PageInputError):
        raise
    except Exception as error:
        print(
            f'[PRODUCT_PAGE_PARSER][PAGE_REQUEST][FAILURE] Загрузка завершилась '
            f'ошибкой {type(error).__name__}.', flush=True,
        )
        raise
    print(
        f'[PRODUCT_PAGE_PARSER][PAGE_REQUEST][SUCCESS] Получено {len(html)} символов HTML.',
        flush=True,
    )
    return html


def _text_field(document: BeautifulSoup, selector: str) -> str:
    """Возвращает текст первого элемента по селектору или пустую строку."""
    if not selector:
        return ''
    element = document.select_one(selector)
    return element.get_text(' ', strip=True) if element else ''


def _extract_product_id(document: BeautifulSoup, site_config: Mapping[str, object]) -> str:
    """Извлекает числовой идентификатор товара из страницы по доменному формату.

    Способ задаётся в профиле сайта: либо атрибут элемента
    (``product_id_attribute``), либо регулярное выражение по HTML элемента
    (``product_id_pattern``). Пустая строка означает, что ID на странице нет.
    """
    selector = str(site_config.get('product_id', '')).strip()
    if not selector:
        return ''
    element = document.select_one(selector)
    if element is None:
        return ''
    id_pattern = str(site_config.get('product_id_pattern', '')).strip()
    if id_pattern:
        match = re.search(id_pattern, str(element))
        return match.group(1).strip() if match else ''
    id_attribute = str(site_config.get('product_id_attribute', '')).strip()
    return str(element.get(id_attribute, '')).strip() if id_attribute else ''


def _extract_tabs(document: BeautifulSoup, site_config: Mapping[str, object]) -> dict[str, str]:
    """Извлекает содержимое вкладок «Описание», «Характеристики», «Комплектация».

    В шаблоне каждая вкладка — пара ``a.tabs__nav`` + следующий за ней
    ``div.tabs__content``. Заголовок вкладки сопоставляется с полем по
    ключевому слову, содержимое сохраняется как HTML (с фолбэком на текст).
    """
    result = {'description': '', 'specifications': '', 'package': ''}
    container_selector = str(site_config.get('product_tabs', '')).strip()
    nav_selector = str(site_config.get('product_tabs_nav', '')).strip()
    if not container_selector or not nav_selector:
        return result
    container = document.select_one(container_selector)
    if container is None:
        return result
    for nav in container.select(nav_selector):
        label = nav.get_text(' ', strip=True).casefold()
        field = next(
            (candidate for candidate, marker in TAB_FIELD_RULES if marker in label),
            None,
        )
        if field is None:
            continue
        # find_next_sibling('div') пропускает текстовые узлы-переводы строк между
        # заголовком вкладки и её контентом, возвращая следующий блок div.
        content = nav.find_next_sibling('div')
        if content is None:
            continue
        html = content.decode_contents().strip()
        result[field] = html or content.get_text('\n', strip=True)
    return result


def _extract_recommended(document: BeautifulSoup, site_config: Mapping[str, object]) -> str:
    """Возвращает HTML элементов списка рекомендуемых товаров."""
    selector = str(site_config.get('recommended_products', '')).strip()
    if not selector:
        return ''
    slider = document.select_one(selector)
    if slider is None:
        return ''
    items = slider.select('li')
    if items:
        return '\n'.join(str(item) for item in items)
    return slider.decode_contents().strip()


def _extract_fields(html: str, site_config: Mapping[str, object]) -> dict[str, str]:
    """Парсит страницу товара и возвращает словарь полей для сохранения."""
    document = BeautifulSoup(html, 'html.parser')
    fields = {
        'product_id': _extract_product_id(document, site_config),
        'product_name': _text_field(document, str(site_config.get('product_name', ''))),
        'article': _text_field(document, str(site_config.get('product_article', ''))),
        'price': _text_field(document, str(site_config.get('product_price', ''))),
    }
    fields.update(_extract_tabs(document, site_config))
    fields['recommended'] = _extract_recommended(document, site_config)
    return fields


def run_product_page_parser(
    site_config: Mapping[str, object] | None = None,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductPageParserResult:
    """Собирает данные со страниц товаров и сохраняет их в базу сайта.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер.
    """
    print('[PRODUCT_PAGE_PARSER][START][SUCCESS] Запуск получения данных со страниц.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')
    if site_config is None:
        raise ValueError('Для получения данных требуется конфигурация сайта.')
    domain = str(site_config.get('domain', ''))
    products_table = str(site_config.get('products_table', 'products'))
    print(
        f'[PRODUCT_PAGE_PARSER][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    engine = site_database_engine(site_config, 'PRODUCT_PAGE_PARSER')
    counts = {'processed': 0, 'saved': 0, 'failed': 0}
    try:
        with engine.connect() as connection:
            urls = fetch_unparsed_product_urls(connection, products_table)
        total = len(urls)
        print(
            f'[PRODUCT_PAGE_PARSER][TOTAL][INFO] Страниц товаров к обработке: {total}.',
            flush=True,
        )
        report(
            total_count=total, candidate_count=total, processed_count=0,
            error_count=0, message=f'Найдено товаров: {total}.',
        )

        for index, url in enumerate(urls, start=1):
            _check_stop(stop_event, 'ITEM')
            print(f'[PRODUCT_PAGE_PARSER][ITEM][START] Товар {index}/{total}.', flush=True)
            try:
                html = _request_page(url)
                fields = _extract_fields(html, site_config)
                if not any(fields.values()):
                    raise PageFetchError('Со страницы не извлечено ни одного поля.')
                with engine.begin() as connection:
                    update_product_data(connection, products_table, url, fields)
                counts['saved'] += 1
                print(
                    f'[PRODUCT_PAGE_PARSER][ITEM][SUCCESS] Товар {index}/{total}: '
                    f'поля сохранены.', flush=True,
                )
            except (PageFetchError, PageInputError, SelectorSyntaxError) as error:
                counts['failed'] += 1
                print(
                    f'[PRODUCT_PAGE_PARSER][ITEM][FAILURE] Товар {index}/{total}: '
                    f'{type(error).__name__}.', flush=True,
                )
            counts['processed'] += 1
            report(
                total_count=total, candidate_count=total, processed_count=index,
                error_count=counts['failed'],
                message=f'Обработано {index} из {total}',
            )
            if index < total:
                _sleep_between_iterations(stop_event, 'ITEM')
    finally:
        engine.dispose()

    result = ProductPageParserResult(
        total=total,
        processed=counts['processed'],
        saved=counts['saved'],
        failed=counts['failed'],
    )
    _check_stop(stop_event, 'FINISH')
    print(
        f'[PRODUCT_PAGE_PARSER][FINISH][SUCCESS] Обработано: {result.processed}; '
        f'сохранено: {result.saved}; с ошибками: {result.failed}.',
        flush=True,
    )
    report(
        total_count=total, candidate_count=total, processed_count=total,
        error_count=counts['failed'],
        message='Получение данных завершено.',
    )
    return result


__all__ = [
    'ProductPageParserResult',
    'ProductPageParserStopped',
    'run_product_page_parser',
]
