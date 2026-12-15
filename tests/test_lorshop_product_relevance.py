"""Офлайн-проверки проектного сценария релевантности для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_relevance
from scenarios.lorshop.lorshop_product_relevance import LORSHOP_SITE_CONFIG
from scenarios.product_relevance import ProductRelevanceResult


def _make_result() -> ProductRelevanceResult:
    return ProductRelevanceResult(
        total=1, candidate_count=1, processed=1, saved=1, failed=0, words_found=2,
    )


class LorshopProductRelevanceTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_relevance.run_product_relevance',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_relevance(worker_count=4)

        self.assertIs(got, result)
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_SITE_CONFIG)
        self.assertEqual(LORSHOP_SITE_CONFIG['domain'], 'lorshop.ru')
        self.assertEqual(kwargs['worker_count'], 4)


if __name__ == '__main__':
    unittest.main()
