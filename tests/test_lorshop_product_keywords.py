"""Офлайн-проверки проектного сценария ключевых фраз для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_keywords
from scenarios.lorshop.lorshop_product_keywords import (
    LORSHOP_PRODUCT_KEYWORDS_SITE_CONFIG,
)
from scenarios.product_keywords import ProductKeywordsResult


def _make_result() -> ProductKeywordsResult:
    return ProductKeywordsResult(total=2, batches=1, processed=1, saved=2, failed=0)


class LorshopProductKeywordsTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_keywords.run_product_keywords',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_keywords()

        self.assertIs(got, result)
        engine.assert_called_once()
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_PRODUCT_KEYWORDS_SITE_CONFIG)
        self.assertEqual(LORSHOP_PRODUCT_KEYWORDS_SITE_CONFIG['domain'], 'lorshop.ru')
        self.assertIsNone(kwargs['stop_event'])
        self.assertIsNone(kwargs['progress_callback'])


if __name__ == '__main__':
    unittest.main()
