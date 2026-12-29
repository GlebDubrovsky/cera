"""Офлайн-проверки проектных сценариев заполнения описаний для gnkmed.ru."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from config.config import SITE_CONFIGS
from scenarios.gnkmed import (
    run_gnkmed_product_description,
    run_gnkmed_product_description_insert,
    run_gnkmed_product_keywords,
    run_gnkmed_product_page_parser,
    run_gnkmed_product_relevance,
    run_gnkmed_product_serp,
    run_gnkmed_product_words_selection,
)

GNKMED_SITE_CONFIG = SITE_CONFIGS['gnkmed']


class GnkmedProductScenariosTests(unittest.TestCase):
    def test_page_parser_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_page_parser.run_product_page_parser',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_page_parser()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_keywords_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_keywords.run_product_keywords',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_keywords()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_serp_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_serp.run_product_serp',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_serp()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_relevance_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_relevance.run_product_relevance',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_relevance()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_words_selection_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_words_selection.run_product_words_selection',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_words_selection()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_description_uses_gnkmed_config(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_description.run_product_description',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_description()
        self.assertIs(engine.call_args.kwargs['site_config'], GNKMED_SITE_CONFIG)

    def test_description_insert_passes_credentials(self) -> None:
        with patch(
            'scenarios.gnkmed.gnkmed_product_description_insert.run_product_description_insert',
            return_value=MagicMock(),
        ) as engine:
            run_gnkmed_product_description_insert()
        kwargs = engine.call_args.kwargs
        self.assertIs(kwargs['site_config'], GNKMED_SITE_CONFIG)
        self.assertIn('credentials', kwargs)
        self.assertEqual(
            set(kwargs['credentials']),
            {'authorization_page', 'login', 'password'},
        )

    def test_domain_is_gnkmed(self) -> None:
        self.assertEqual(GNKMED_SITE_CONFIG['domain'], 'gnkmed.ru')
        self.assertEqual(GNKMED_SITE_CONFIG['contact_email'], 'info@gnkmed.ru')


if __name__ == '__main__':
    unittest.main()
