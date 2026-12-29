"""Офлайн-проверки проектных сценариев заполнения описаний для riester.su."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from config.config import SITE_CONFIGS
from scenarios.riester import (
    run_riester_product_description,
    run_riester_product_description_insert,
    run_riester_product_keywords,
    run_riester_product_page_parser,
    run_riester_product_relevance,
    run_riester_product_serp,
    run_riester_product_words_selection,
)

RIESTER_SITE_CONFIG = SITE_CONFIGS['riester']


class RiesterProductScenariosTests(unittest.TestCase):
    def test_page_parser_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_page_parser.run_product_page_parser',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_page_parser()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_keywords_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_keywords.run_product_keywords',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_keywords()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_serp_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_serp.run_product_serp',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_serp()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_relevance_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_relevance.run_product_relevance',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_relevance()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_words_selection_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_words_selection.run_product_words_selection',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_words_selection()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_description_uses_riester_config(self) -> None:
        with patch(
            'scenarios.riester.riester_product_description.run_product_description',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_description()
        self.assertIs(engine.call_args.kwargs['site_config'], RIESTER_SITE_CONFIG)

    def test_description_insert_passes_credentials(self) -> None:
        with patch(
            'scenarios.riester.riester_product_description_insert.run_product_description_insert',
            return_value=MagicMock(),
        ) as engine:
            run_riester_product_description_insert()
        kwargs = engine.call_args.kwargs
        self.assertIs(kwargs['site_config'], RIESTER_SITE_CONFIG)
        self.assertIn('credentials', kwargs)
        self.assertEqual(
            set(kwargs['credentials']),
            {'authorization_page', 'login', 'password'},
        )

    def test_domain_is_riester(self) -> None:
        self.assertEqual(RIESTER_SITE_CONFIG['domain'], 'riester.su')
        self.assertEqual(RIESTER_SITE_CONFIG['contact_email'], 'info@riester.su')


if __name__ == '__main__':
    unittest.main()
