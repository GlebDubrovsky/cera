"""Офлайн-проверки универсального сценария «Проверка ссылок»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.link_checker import run_link_checker

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'categories_table': 'lorshop_categories',
    'products_table': 'lorshop_products',
}


class FakeEngine:
    """Подменяет SQLAlchemy-движок: connect и транзакции ничего не делают."""

    def __init__(self) -> None:
        self.disposed = False

    def connect(self):
        return _FakeConnection()

    def begin(self):
        return _FakeConnection()

    def dispose(self) -> None:
        self.disposed = True


class _FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class LinkCheckerTests(unittest.TestCase):
    def test_marks_broken_urls_in_both_tables(self) -> None:
        with patch('scenarios.link_checker.link_checker.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_checker.link_checker.fetch_table_urls', side_effect=[['https://lorshop.ru/cat/'], ['https://lorshop.ru/cat/p/']]), \
             patch('scenarios.link_checker.link_checker._check_entry_status', return_value=0), \
             patch('scenarios.link_checker.link_checker.update_url_status') as update_mock:
            result = run_link_checker(site_config=SITE_CONFIG)

        self.assertEqual(result.total, 2)
        self.assertEqual(result.working, 0)
        self.assertEqual(result.broken, 2)
        self.assertEqual(result.categories_broken, 1)
        self.assertEqual(result.products_broken, 1)
        self.assertEqual(update_mock.call_count, 2)

    def test_keeps_working_urls(self) -> None:
        with patch('scenarios.link_checker.link_checker.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_checker.link_checker.fetch_table_urls', side_effect=[['https://lorshop.ru/cat/'], []]), \
             patch('scenarios.link_checker.link_checker._check_entry_status', return_value=200), \
             patch('scenarios.link_checker.link_checker.update_url_status') as update_mock:
            result = run_link_checker(site_config=SITE_CONFIG)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.working, 1)
        self.assertEqual(result.broken, 0)
        update_mock.assert_called_once()

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_link_checker()

    def test_checks_only_categories_scope(self) -> None:
        with patch('scenarios.link_checker.link_checker.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_checker.link_checker.fetch_table_urls', side_effect=[['https://lorshop.ru/cat/']]) as fetch_mock, \
             patch('scenarios.link_checker.link_checker._check_entry_status', return_value=200), \
             patch('scenarios.link_checker.link_checker.update_url_status') as update_mock:
            result = run_link_checker(site_config=SITE_CONFIG, scope='categories')

        self.assertEqual(result.total, 1)
        self.assertEqual(result.working, 1)
        self.assertEqual(result.broken, 0)
        fetch_mock.assert_called_once()
        update_mock.assert_called_once()

    def test_checks_only_products_scope(self) -> None:
        with patch('scenarios.link_checker.link_checker.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.link_checker.link_checker.fetch_table_urls', side_effect=[['https://lorshop.ru/cat/p/']]) as fetch_mock, \
             patch('scenarios.link_checker.link_checker._check_entry_status', return_value=0), \
             patch('scenarios.link_checker.link_checker.update_url_status') as update_mock:
            result = run_link_checker(site_config=SITE_CONFIG, scope='products')

        self.assertEqual(result.total, 1)
        self.assertEqual(result.working, 0)
        self.assertEqual(result.broken, 1)
        self.assertEqual(result.products_broken, 1)
        fetch_mock.assert_called_once()
        update_mock.assert_called_once()

    def test_rejects_unknown_scope(self) -> None:
        with self.assertRaises(ValueError):
            run_link_checker(site_config=SITE_CONFIG, scope='bogus')

    def test_rejects_invalid_worker_count(self) -> None:
        with self.assertRaises(ValueError):
            run_link_checker(site_config=SITE_CONFIG, worker_count=0)


if __name__ == '__main__':
    unittest.main()
