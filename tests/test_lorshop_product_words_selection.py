"""Офлайн-проверки проектного сценария отбора слов для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_words_selection
from scenarios.lorshop.lorshop_product_words_selection import LORSHOP_SITE_CONFIG
from scenarios.product_words_selection import ProductWordsSelectionResult


def _make_result() -> ProductWordsSelectionResult:
    return ProductWordsSelectionResult(total=1, candidate_count=1, processed=1, saved=1, failed=0)


class LorshopProductWordsSelectionTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_words_selection.run_product_words_selection',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_words_selection()

        self.assertIs(got, result)
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_SITE_CONFIG)
        self.assertEqual(LORSHOP_SITE_CONFIG['domain'], 'lorshop.ru')


if __name__ == '__main__':
    unittest.main()
