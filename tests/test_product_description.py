"""Офлайн-проверки универсального сценария «Генерация описания»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_description import run_product_description
from scenarios.product_description.product_description import _clean_description_answer

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'products_table': 'lorshop_products',
}


class FakeEngine:
    def connect(self):
        return _FakeConnection()

    def begin(self):
        return _FakeConnection()

    def dispose(self) -> None:
        pass


class _FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class DescriptionValidatorTests(unittest.TestCase):
    def test_accepts_wrapped_article(self) -> None:
        html = '<article class="lsd-wrap"><p>Текст</p></article>'
        self.assertEqual(_clean_description_answer(html), html)

    def test_rejects_missing_wrapper(self) -> None:
        with self.assertRaises(ValueError):
            _clean_description_answer('<p>Текст</p>')

    def test_rejects_empty_answer(self) -> None:
        with self.assertRaises(ValueError):
            _clean_description_answer('')


class ProductDescriptionTests(unittest.TestCase):
    def test_generates_and_saves_description(self) -> None:
        candidates = [{
            'url': 'https://lorshop.ru/product/1',
            'product_name': 'Аудиометр',
            'package': '',
            'specifications': '',
            'select_imp_words': '["слово1", "слово2"]',
        }]
        html = '<article class="lsd-wrap"><p>Описание</p></article>'

        with patch('scenarios.product_description.product_description.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_description.product_description.fetch_description_candidates', return_value=candidates), \
             patch('modules.openai_api.completion_options.chat_completion_with_retries', return_value=html), \
             patch('scenarios.product_description.product_description.update_description', return_value=1) as update_mock:
            result = run_product_description(site_config=SITE_CONFIG)

        self.assertEqual(result.saved, 1)
        self.assertEqual(update_mock.call_count, 1)

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_description()


if __name__ == '__main__':
    unittest.main()
