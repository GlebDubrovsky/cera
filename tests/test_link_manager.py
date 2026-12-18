"""Офлайн-проверки универсального сценария «Менеджер ссылок»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.link_manager import run_link_manager
from scenarios.link_manager.link_manager import _classify_url, _normalize_urls

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'categories_table': 'lorshop_categories',
    'products_table': 'lorshop_products',
    'category_slash_count': 5,
    'product_slash_count': 6,
}

CATEGORY_URL = 'https://lorshop.ru/catalog/audiometry-maico-germaniya/'
PRODUCT_URL = 'https://lorshop.ru/catalog/audiometry-maico-germaniya/maico-ma-52/'


class FakeEngine:
    """Подменяет SQLAlchemy-движок: транзакции ничего не делают."""

    def __init__(self) -> None:
        self.disposed = False

    def begin(self):
        return _FakeTransaction()

    def dispose(self) -> None:
        self.disposed = True


class _FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class LinkManagerTests(unittest.TestCase):
    def test_classify_url_by_slash_count(self) -> None:
        self.assertEqual(_classify_url(CATEGORY_URL, SITE_CONFIG), 'category')
        self.assertEqual(_classify_url(PRODUCT_URL, SITE_CONFIG), 'product')
        self.assertEqual(_classify_url('https://lorshop.ru/', SITE_CONFIG), 'unknown')

    def test_normalize_urls_deduplicates_and_strips(self) -> None:
        self.assertEqual(
            _normalize_urls([CATEGORY_URL, '  ', CATEGORY_URL, ' ' + PRODUCT_URL]),
            [CATEGORY_URL, PRODUCT_URL],
        )

    def test_add_inserts_working_classified_urls(self) -> None:
        with patch('scenarios.link_manager.link_manager._check_status', return_value=200), \
             patch('scenarios.link_manager.link_manager._database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_manager.link_manager._url_exists', return_value=False), \
             patch('scenarios.link_manager.link_manager._insert_url') as insert_mock, \
             patch('scenarios.link_manager.link_manager._sleep_between_iterations'):
            result = run_link_manager([CATEGORY_URL, PRODUCT_URL], 'add', site_config=SITE_CONFIG)

        self.assertEqual(result.categories_added, 1)
        self.assertEqual(result.products_added, 1)
        self.assertEqual(result.working, 2)
        self.assertEqual(insert_mock.call_count, 2)
        for call in insert_mock.call_args_list:
            self.assertEqual(call.args[3], 200)

    def test_remove_deletes_classified_urls(self) -> None:
        with patch('scenarios.link_manager.link_manager._database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_manager.link_manager._delete_url', return_value=1), \
             patch('scenarios.link_manager.link_manager._sleep_between_iterations'):
            result = run_link_manager([CATEGORY_URL, PRODUCT_URL], 'remove', site_config=SITE_CONFIG)

        self.assertEqual(result.categories_removed, 1)
        self.assertEqual(result.products_removed, 1)


if __name__ == '__main__':
    unittest.main()
