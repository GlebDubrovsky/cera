"""Офлайн-проверки проектного сценария менеджера ссылок gnkmed.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.link_manager import LinkManagerResult
from scenarios.gnkmed import run_gnkmed_link_manager
from scenarios.gnkmed.gnkmed_link_manager import GNKMED_LINK_MANAGER_SITE_CONFIG


def _make_result(action: str = 'add') -> LinkManagerResult:
    return LinkManagerResult(
        action=action, total=1, working=1, broken=0, unclassified=0,
        categories_added=1, products_added=0, categories_skipped=0, products_skipped=0,
        categories_removed=0, products_removed=0, categories_not_found=0, products_not_found=0,
    )


class GnkmedLinkManagerTests(unittest.TestCase):
    def test_runs_universal_scenario_with_gnkmed_config(self) -> None:
        result = _make_result()

        with patch(
            'scenarios.gnkmed.gnkmed_link_manager.run_link_manager',
            return_value=result,
        ) as engine:
            got = run_gnkmed_link_manager(['https://gnkmed.ru/catalog/a/'], 'add')

        self.assertIs(got, result)
        engine.assert_called_once()
        positional, options = engine.call_args
        self.assertEqual(positional, (['https://gnkmed.ru/catalog/a/'], 'add'))
        self.assertIs(options['site_config'], GNKMED_LINK_MANAGER_SITE_CONFIG)
        self.assertEqual(GNKMED_LINK_MANAGER_SITE_CONFIG['domain'], 'gnkmed.ru')
        self.assertEqual(GNKMED_LINK_MANAGER_SITE_CONFIG['category_slash_count'], 5)
        self.assertEqual(GNKMED_LINK_MANAGER_SITE_CONFIG['product_slash_count'], 6)
        self.assertIsNone(options['stop_event'])
        self.assertIsNone(options['progress_callback'])


if __name__ == '__main__':
    unittest.main()
