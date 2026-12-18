"""Общая работа с выделенной базой данных сайта.

Объединяет создание движка для базы конкретного сайта и типовые операции с
таблицами ссылок. Используется сценариями, которые обращаются к базам сайтов
(менеджер и проверка ссылок).
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from config.config import get_database_url
from shared.database import create_database_engine, normalize_database_url


def site_database_engine(site_config: Mapping[str, object], module: str = 'SITE_DB') -> Engine:
    """Создаёт движок для базы сайта, подменяя имя базы в DATABASE_URL."""
    database_url = get_database_url()
    if not database_url:
        print(f'[{module}][DB][FAILURE] Переменная DATABASE_URL не задана.', flush=True)
        raise ValueError('Переменная DATABASE_URL не задана.')
    database_name = str(site_config.get('database_name', '')).strip()
    if not database_name:
        print(f'[{module}][DB][FAILURE] Для сайта не задано имя базы данных.', flush=True)
        raise ValueError('Для сайта не задано имя базы данных.')
    url = make_url(normalize_database_url(database_url)).set(database=database_name)
    print(f'[{module}][DB][SUCCESS] Подключение к базе {database_name}.', flush=True)
    return create_database_engine(url.render_as_string(hide_password=False))


def fetch_table_urls(connection, table: str) -> list[str]:
    """Возвращает непустые URL из колонки ``url`` таблицы ссылок."""
    rows = connection.execute(text(f'SELECT url FROM "{table}"')).fetchall()
    return [str(row[0]).strip() for row in rows if row[0] and str(row[0]).strip()]


def fetch_unparsed_product_urls(connection, table: str) -> list[str]:
    """Возвращает URL товаров, для которых ещё не собран ``product_id``.

    Сценарий «Получение данных со страницы» обрабатывает только строки с
    пустым ``product_id``, чтобы повторный прогон не перезаписывал данные
    уже обработанных товаров.
    """
    rows = connection.execute(
        text(
            f'SELECT url FROM "{table}" '
            "WHERE COALESCE(TRIM(product_id), '') = ''"
        ),
    ).fetchall()
    return [str(row[0]).strip() for row in rows if row[0] and str(row[0]).strip()]


def update_url_status(connection, table: str, url: str, status: int) -> int:
    """Обновляет ``status_url`` для URL и возвращает число обновлённых строк."""
    result = connection.execute(
        text(f'UPDATE "{table}" SET status_url = :status WHERE url = :url'),
        {'status': status, 'url': url},
    )
    return int(result.rowcount or 0)


# Колонки данных товара, которые заполняет сценарий «Получение данных со страницы».
PRODUCT_DATA_COLUMNS = (
    'product_id', 'product_name', 'article', 'price', 'description',
    'specifications', 'package', 'recommended',
)


def update_product_data(connection, table: str, url: str, data: Mapping[str, str]) -> int:
    """Записывает поля товара в таблицу по ``url`` и возвращает число строк.

    Обновляются только колонки из фиксированного списка ``PRODUCT_DATA_COLUMNS``,
    переданные в ``data``, чтобы пользовательские ключи не попадали в SQL.
    """
    columns = [column for column in PRODUCT_DATA_COLUMNS if column in data]
    if not columns:
        return 0
    assignments = ', '.join(f'"{column}" = :{column}' for column in columns)
    params: dict[str, str] = {'url': url}
    params.update({column: str(data[column]) for column in columns})
    result = connection.execute(
        text(f'UPDATE "{table}" SET {assignments} WHERE url = :url'),
        params,
    )
    return int(result.rowcount or 0)


def fetch_products_without_keyword(connection, table: str) -> list[tuple[str, str]]:
    """Возвращает пары ``(product_id, product_name)`` товаров без ключевой фразы.

    Отбираются рабочие товары (``status_url = 200``), у которых ``keyword``
    пуст или NULL и задан непустой ``product_id``.
    """
    rows = connection.execute(
        text(
            f'SELECT product_id, product_name FROM "{table}" '
            'WHERE status_url = 200 AND (keyword IS NULL OR keyword = \'\') '
            'AND product_id IS NOT NULL AND product_id != \'\''
        ),
    ).fetchall()
    return [
        (str(row[0]).strip(), str(row[1] or '').strip())
        for row in rows
        if row[0] and str(row[0]).strip()
    ]


def update_keyword(connection, table: str, product_id: str, keyword: str) -> int:
    """Записывает ``keyword`` в строку товара по ``product_id`` и возвращает счётчик."""
    result = connection.execute(
        text(f'UPDATE "{table}" SET keyword = :keyword WHERE product_id = :product_id'),
        {'keyword': keyword, 'product_id': product_id},
    )
    return int(result.rowcount or 0)


# Колонки с URL конкурентов и метриками релевантности, заполняемые сценариями
# «Поиск SERP» и «Стартовая релевантность».
SERP_COLUMNS = ('comp_yandex', 'comp_google')
RELEVANCE_METRIC_COLUMNS = ('score_before', 'reach_before', 'density_before')


def fetch_serp_candidates(connection, table: str) -> list[tuple[str, str]]:
    """Возвращает пары ``(url, keyword)`` товаров без SERP-URL.

    Отбираются товары с непустым ``keyword`` и пустыми ``comp_yandex``/
    ``comp_google``, чтобы собрать для них выдачу конкурентов.
    """
    rows = connection.execute(
        text(
            f'SELECT url, keyword FROM "{table}" '
            "WHERE COALESCE(TRIM(keyword), '') <> '' "
            'AND comp_yandex IS NULL AND comp_google IS NULL '
            'ORDER BY url'
        ),
    ).fetchall()
    return [
        (str(row[0]).strip(), str(row[1]).strip())
        for row in rows
        if row[0] and str(row[0]).strip()
    ]


def update_serp_urls(connection, table: str, url: str, results: Mapping[str, list[str]]) -> int:
    """Записывает найденные URL выдачи (JSON-строки) в SERP-колонки по ``url``."""
    columns = [column for column in SERP_COLUMNS if column in results and results[column]]
    if not columns:
        return 0
    assignments = ', '.join(f'"{column}" = :{column}' for column in columns)
    params: dict[str, str] = {'url': url}
    for column in columns:
        params[column] = json.dumps(list(results[column]), ensure_ascii=False)
    result = connection.execute(
        text(f'UPDATE "{table}" SET {assignments} WHERE url = :url'),
        params,
    )
    return int(result.rowcount or 0)


def fetch_relevance_candidates(connection, table: str) -> list[Mapping[str, object]]:
    """Возвращает строки товаров без важных слов, но с SERP-URL.

    Выборка по ключу ``url`` вместе с ``keyword``, ``comp_yandex`` и ``comp_google``,
    чтобы сценарий рассчитал метрики конкурентного покрытия.
    """
    return connection.execute(
        text(
            f'SELECT url, keyword, comp_yandex, comp_google FROM "{table}" '
            "WHERE COALESCE(TRIM(important_words), '') = '' "
            'AND (comp_yandex IS NOT NULL OR comp_google IS NOT NULL) ORDER BY url'
        ),
    ).mappings().all()


def update_relevance_metrics(connection, table: str, url: str, values: Mapping[str, object]) -> int:
    """Записывает метрики релевантности и важные слова по ``url``."""
    columns = [column for column in RELEVANCE_METRIC_COLUMNS if column in values]
    if values.get('important_words'):
        columns.append('important_words')
    if not columns:
        return 0
    assignments = ', '.join(f'"{column}" = :{column}' for column in columns)
    params: dict[str, object] = {'url': url}
    for column in columns:
        params[column] = values[column]
    result = connection.execute(
        text(f'UPDATE "{table}" SET {assignments} WHERE url = :url'),
        params,
    )
    return int(result.rowcount or 0)


def fetch_words_selection_candidates(connection, table: str) -> list[tuple[str, str, str]]:
    """Возвращает тройки ``(url, product_name, important_words)`` для отбора слов."""
    rows = connection.execute(
        text(
            f'SELECT url, product_name, important_words FROM "{table}" '
            "WHERE COALESCE(TRIM(important_words), '') <> '' "
            "AND COALESCE(TRIM(select_imp_words), '') = '' ORDER BY url"
        ),
    ).fetchall()
    return [
        (str(row[0]).strip(), str(row[1] or '').strip(), row[2])
        for row in rows
        if row[0] and str(row[0]).strip()
    ]


def update_selected_words(connection, table: str, url: str, words: list[str]) -> int:
    """Записывает ``select_imp_words`` (JSON-строку) по ``url``."""
    result = connection.execute(
        text(f'UPDATE "{table}" SET select_imp_words = :words WHERE url = :url'),
        {'words': json.dumps(words, ensure_ascii=False), 'url': url},
    )
    return int(result.rowcount or 0)


def fetch_description_candidates(connection, table: str) -> list[Mapping[str, object]]:
    """Возвращает строки товаров, готовых к генерации описания.

    Отбираются товары со статусом ``description_status = 'target'``, непустым
    ``select_imp_words`` и пустым ``new_description``. Для промпта нужны ссылка,
    название, комплектация, характеристики и выбранные слова.
    """
    return connection.execute(
        text(
            f'SELECT url, product_name, package, specifications, select_imp_words '
            f'FROM "{table}" '
            "WHERE description_status = 'target' "
            "AND COALESCE(TRIM(select_imp_words), '') <> '' "
            "AND COALESCE(TRIM(new_description), '') = '' ORDER BY url"
        ),
    ).mappings().all()


def update_description(connection, table: str, url: str, html: str) -> int:
    """Записывает сгенерированный HTML-описание в ``new_description`` по ``url``."""
    result = connection.execute(
        text(f'UPDATE "{table}" SET new_description = :html WHERE url = :url'),
        {'html': html, 'url': url},
    )
    return int(result.rowcount or 0)


def fetch_insert_candidates(connection, table: str) -> list[Mapping[str, object]]:
    """Возвращает строки товаров, готовых к вставке описания в админку.

    Отбираются товары со статусом ``description_status = 'target'``, непустым
    ``new_description`` и заданным ``product_id``. Для вставки нужны URL записи,
    идентификатор товара и готовый HTML.
    """
    return connection.execute(
        text(
            f'SELECT url, product_id, new_description FROM "{table}" '
            "WHERE description_status = 'target' "
            "AND COALESCE(TRIM(new_description), '') <> '' "
            "AND product_id IS NOT NULL AND product_id <> '' ORDER BY url"
        ),
    ).mappings().all()


def update_description_status(
    connection, table: str, url: str, status: str = 'updated',
) -> int:
    """Записывает новый ``description_status`` по ``url`` и возвращает счётчик."""
    result = connection.execute(
        text(f'UPDATE "{table}" SET description_status = :status WHERE url = :url'),
        {'status': status, 'url': url},
    )
    return int(result.rowcount or 0)
