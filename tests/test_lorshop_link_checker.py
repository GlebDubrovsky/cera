"""Офлайн-проверки проектного сценария проверки ссылок lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.link_checker import LinkCheckerResult
from scenarios.lorshop import run_lorshop_link_checker
from scenarios.lorshop.lorshop_link_checker import LORSHOP_LINK_CHECKER_SITE_CONFIG


def _make_result() -> LinkCheckerResult:
    return LinkCheckerResult(
        total=2, working=1, broken=1, categories_broken=1, products_broken=0,
    )


class LorshopLinkCheckerTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.lorshop.lorshop_link_checker.run_link_checker',
            return_value=result,
        ) as engine:
            got = run_lorshop_link_checker()

        self.assertIs(got, result)
        engine.assert_called_once()
        args, kwargs = engine.call_args
        self.assertEqual(args, ())
        self.assertIs(kwargs['site_config'], LORSHOP_LINK_CHECKER_SITE_CONFIG)
        self.assertEqual(LORSHOP_LINK_CHECKER_SITE_CONFIG['domain'], 'lorshop.ru')
        self.assertEqual(kwargs['scope'], 'all')
        self.assertEqual(kwargs['worker_count'], 5)
        self.assertIsNone(kwargs['stop_event'])
        self.assertIsNone(kwargs['progress_callback'])


if __name__ == '__main__':
    unittest.main()
