"""Офлайн-проверки проектного сценария менеджера ссылок riester.su."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.link_manager import LinkManagerResult
from scenarios.riester import run_riester_link_manager
from scenarios.riester.riester_link_manager import RIESTER_LINK_MANAGER_SITE_CONFIG


def _make_result(action: str = 'add') -> LinkManagerResult:
    return LinkManagerResult(
        action=action, total=1, working=1, broken=0, unclassified=0,
        categories_added=1, products_added=0, categories_skipped=0, products_skipped=0,
        categories_removed=0, products_removed=0, categories_not_found=0, products_not_found=0,
    )


class RiesterLinkManagerTests(unittest.TestCase):
    def test_runs_universal_scenario_with_riester_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.riester.riester_link_manager.run_link_manager',
            return_value=result,
        ) as engine:
            got = run_riester_link_manager(['https://riester.su/catalog/a/'], 'add')

        self.assertIs(got, result)
        engine.assert_called_once()
        positional, options = engine.call_args
        self.assertEqual(positional, (['https://riester.su/catalog/a/'], 'add'))
        self.assertIs(options['site_config'], RIESTER_LINK_MANAGER_SITE_CONFIG)
        self.assertEqual(RIESTER_LINK_MANAGER_SITE_CONFIG['domain'], 'riester.su')
        self.assertEqual(RIESTER_LINK_MANAGER_SITE_CONFIG['category_slash_count'], 5)
        self.assertEqual(RIESTER_LINK_MANAGER_SITE_CONFIG['product_slash_count'], 6)
        self.assertIsNone(options['stop_event'])
        self.assertIsNone(options['progress_callback'])


if __name__ == '__main__':
    unittest.main()
