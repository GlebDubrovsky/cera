"""Офлайн-проверки универсального сценария «Поиск SERP»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_serp import run_product_serp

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


def _serp_answer() -> list[dict]:
    return [{'results': [{'url': 'https://competitor.ru/a'}, {'url': 'https://competitor.ru/b'}]}]


class ProductSerpTests(unittest.TestCase):
    def test_collects_and_saves_serp(self) -> None:
        candidates = [('https://lorshop.ru/product/1', 'аудиометр купить')]

        def search_runner(module_id, phrases, **kwargs):
            if module_id == 'serp':
                return _serp_answer()
            return [{'error': 'unused'}]

        with patch('scenarios.product_serp.product_serp.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_serp.product_serp.fetch_serp_candidates', return_value=candidates), \
             patch('scenarios.product_serp.product_serp.update_serp_urls', return_value=1) as update_mock:
            result = run_product_serp(
                site_config=SITE_CONFIG,
                worker_count=1,
                search_runner=search_runner,
            )

        self.assertEqual(result.candidate_count, 1)
        self.assertEqual(result.saved, 1)
        self.assertEqual(update_mock.call_count, 1)

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_serp()

    def test_rejects_invalid_workers(self) -> None:
        with self.assertRaises(ValueError):
            run_product_serp(site_config=SITE_CONFIG, worker_count=0)


if __name__ == '__main__':
    unittest.main()
