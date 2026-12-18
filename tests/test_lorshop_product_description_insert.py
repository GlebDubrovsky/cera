"""Офлайн-проверки проектного сценария вставки описания для lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_product_description_insert
from scenarios.lorshop.lorshop_product_description_insert import LORSHOP_SITE_CONFIG


def _make_result() -> dict[str, int | str]:
    return {
        'status': 'completed', 'total_count': 1, 'candidate_count': 1,
        'processed_count': 1, 'error_count': 0,
    }


class LorshopProductDescriptionInsertTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_product_description_insert.run_product_description_insert',
            return_value=result,
        ) as engine:
            got = run_lorshop_product_description_insert()

        self.assertIs(got, result)
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_SITE_CONFIG)
        self.assertEqual(LORSHOP_SITE_CONFIG['domain'], 'lorshop.ru')


if __name__ == '__main__':
    unittest.main()
