"""Офлайн-проверки универсального сценария «Отбор важных слов»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_words_selection import run_product_words_selection
from scenarios.product_words_selection.product_words_selection import _validate_word_list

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


class WordsSelectionValidatorTests(unittest.TestCase):
    def test_accepts_plain_list(self) -> None:
        self.assertEqual(_validate_word_list('слово, фраза, тест', 4), 'слово, фраза, тест')

    def test_rejects_markup(self) -> None:
        with self.assertRaises(ValueError):
            _validate_word_list('- слово, фраза', 3)

    def test_rejects_multiline(self) -> None:
        with self.assertRaises(ValueError):
            _validate_word_list('слово\nфраза', 3)


class ProductWordsSelectionTests(unittest.TestCase):
    def test_selects_and_saves_words(self) -> None:
        candidates = [('https://lorshop.ru/product/1', 'Аудиометр', '["слово1", "слово2", "слово3"]')]

        with patch('scenarios.product_words_selection.product_words_selection.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_words_selection.product_words_selection.fetch_words_selection_candidates', return_value=candidates), \
             patch('scenarios.product_words_selection.product_words_selection.chat_completion_with_retries', return_value='слово1, слово2'), \
             patch('scenarios.product_words_selection.product_words_selection.update_selected_words', return_value=1) as update_mock:
            result = run_product_words_selection(site_config=SITE_CONFIG)

        self.assertEqual(result.saved, 1)
        self.assertEqual(update_mock.call_count, 1)

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_words_selection()


if __name__ == '__main__':
    unittest.main()
