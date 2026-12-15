"""Офлайн-проверки проектного сценария получения данных для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_page_parser
from scenarios.lorshop.lorshop_product_page_parser import (
    LORSHOP_PRODUCT_PAGE_PARSER_SITE_CONFIG,
)
from scenarios.product_page_parser import ProductPageParserResult


def _make_result() -> ProductPageParserResult:
    return ProductPageParserResult(total=3, processed=3, saved=2, failed=1)


class LorshopProductPageParserTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_page_parser.run_product_page_parser',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_page_parser()

        self.assertIs(got, result)
        engine.assert_called_once()
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_PRODUCT_PAGE_PARSER_SITE_CONFIG)
        self.assertEqual(LORSHOP_PRODUCT_PAGE_PARSER_SITE_CONFIG['domain'], 'lorshop.ru')
        self.assertIsNone(kwargs['stop_event'])
        self.assertIsNone(kwargs['progress_callback'])


if __name__ == '__main__':
    unittest.main()
