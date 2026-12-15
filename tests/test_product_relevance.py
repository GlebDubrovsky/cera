"""Офлайн-проверки универсального сценария «Стартовая релевантность»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_relevance import run_product_relevance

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


class ProductRelevanceTests(unittest.TestCase):
    def test_analyzes_and_saves_metrics(self) -> None:
        row = {
            'url': 'https://lorshop.ru/product/1',
            'keyword': 'аудиометр',
            'comp_yandex': '["https://competitor.ru/a"]',
            'comp_google': None,
        }

        with patch('scenarios.product_relevance.product_relevance.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_relevance.product_relevance.fetch_relevance_candidates', return_value=[row]), \
             patch('scenarios.product_relevance.product_relevance.competitors', return_value=['https://competitor.ru/a']), \
             patch('scenarios.product_relevance.product_relevance.target_metrics', return_value=(1.0, 2.0, 3.0)), \
             patch('scenarios.product_relevance.product_relevance._select_important_words', return_value=['слово']), \
             patch('scenarios.product_relevance.product_relevance.update_relevance_metrics', return_value=1) as update_mock:
            result = run_product_relevance(
                site_config=SITE_CONFIG,
                worker_count=1,
                analysis_runner=lambda payload: None,
            )

        self.assertEqual(result.candidate_count, 1)
        self.assertEqual(result.saved, 1)
        self.assertEqual(update_mock.call_count, 1)

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_relevance()

    def test_rejects_invalid_workers(self) -> None:
        with self.assertRaises(ValueError):
            run_product_relevance(site_config=SITE_CONFIG, worker_count=6)


if __name__ == '__main__':
    unittest.main()
