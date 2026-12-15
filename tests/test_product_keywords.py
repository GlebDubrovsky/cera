"""Офлайн-проверки универсального сценария «Ключевая фраза»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_keywords import run_product_keywords
from scenarios.product_keywords.product_keywords import (
    _extract_keywords,
    _parse_keywords,
)

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'products_table': 'lorshop_products',
}

VALID_ANSWER = (
    '<ul class="product_list">'
    '<li id="12480" class="product">Аудиометр купить</li>'
    '<li id="12481" class="product">Тимпанометр цена</li>'
    '</ul>'
)

PAIRS = [('12480', 'Аудиометр АТ-235'), ('12481', 'Тимпанометр')]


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


class ProductKeywordsValidatorTests(unittest.TestCase):
    def test_extract_trims_around_list(self) -> None:
        answer = 'Пояснение\n' + VALID_ANSWER + '\nдополнение'
        fragment = _extract_keywords(answer)
        self.assertIn('<ul class="product_list">', fragment)
        self.assertNotIn('Пояснение', fragment)
        self.assertNotIn('дополнение', fragment)

    def test_extract_rejects_missing_list(self) -> None:
        with self.assertRaises(ValueError):
            _extract_keywords('нет списка')

    def test_extract_rejects_empty_list(self) -> None:
        with self.assertRaises(ValueError):
            _extract_keywords('<ul class="product_list"></ul>')

    def test_parse_keywords(self) -> None:
        parsed = _parse_keywords(VALID_ANSWER)
        self.assertEqual(
            parsed,
            {'12480': 'Аудиометр купить', '12481': 'Тимпанометр цена'},
        )


class ProductKeywordsTests(unittest.TestCase):
    def test_generates_and_saves_keywords(self) -> None:
        with patch('scenarios.product_keywords.product_keywords.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_keywords.product_keywords.fetch_products_without_keyword', return_value=PAIRS), \
             patch('scenarios.product_keywords.product_keywords.chat_completion_with_retries', return_value=VALID_ANSWER), \
             patch('scenarios.product_keywords.product_keywords.update_keyword', return_value=1) as update_mock:
            result = run_product_keywords(site_config=SITE_CONFIG)

        self.assertEqual(result.total, 2)
        self.assertEqual(result.batches, 1)
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.saved, 2)
        self.assertEqual(result.failed, 0)
        self.assertEqual(update_mock.call_count, 2)

    def test_ignores_unknown_ids(self) -> None:
        answer = (
            '<ul class="product_list">'
            '<li id="12480" class="product">Аудиометр купить</li>'
            '<li id="99999" class="product">Чужой товар</li>'
            '</ul>'
        )
        with patch('scenarios.product_keywords.product_keywords.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_keywords.product_keywords.fetch_products_without_keyword', return_value=PAIRS[:1]), \
             patch('scenarios.product_keywords.product_keywords.chat_completion_with_retries', return_value=answer), \
             patch('scenarios.product_keywords.product_keywords.update_keyword', return_value=1) as update_mock:
            result = run_product_keywords(site_config=SITE_CONFIG)

        self.assertEqual(result.saved, 1)
        self.assertEqual(update_mock.call_count, 1)

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_keywords()

    def test_no_products_raises(self) -> None:
        with patch('scenarios.product_keywords.product_keywords.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_keywords.product_keywords.fetch_products_without_keyword', return_value=[]):
            with self.assertRaises(ValueError):
                run_product_keywords(site_config=SITE_CONFIG)


if __name__ == '__main__':
    unittest.main()
