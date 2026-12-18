"""Офлайн-проверки проектного сценария генерации описания для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_description
from scenarios.lorshop.lorshop_product_description import LORSHOP_SITE_CONFIG
from scenarios.product_description import ProductDescriptionResult


def _make_result() -> ProductDescriptionResult:
    return ProductDescriptionResult(total=1, candidate_count=1, processed=1, saved=1, failed=0)


class LorshopProductDescriptionTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_description.run_product_description',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_description()

        self.assertIs(got, result)
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_SITE_CONFIG)
        self.assertEqual(LORSHOP_SITE_CONFIG['domain'], 'lorshop.ru')


if __name__ == '__main__':
    unittest.main()
