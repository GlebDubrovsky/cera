"""Офлайн-проверки универсального сценария «Вставка описания»."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from scenarios.product_description_insert import run_product_description_insert

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'products_table': 'lorshop_products',
    'input_login': 'input[name="USER_LOGIN"]',
    'input_password': 'input[name="USER_PASSWORD"]',
    'button_login': 'input[name="Login"]',
    'template_edit_product_page': (
        'https://lorshop.ru/bitrix/admin/iblock_element_edit.php?'
        'IBLOCK_ID=33&type=1c_catalog&lang=ru&ID={product_id}&find_section_section=-1&WF=Y'
    ),
    'detail_tab': 'span[title="Детальная информация ( Ctrl+Alt+Q ) "]',
    'html_mode': '#bxed_DETAIL_TEXT_html',
    'html_textarea': 'textarea#bxed_DETAIL_TEXT',
    'save': 'input#save',
}

MODULE = 'scenarios.product_description_insert.product_description_insert'


class ProductDescriptionInsertTests(unittest.TestCase):
    def test_inserts_and_updates_status(self) -> None:
        candidates = [{
            'url': 'https://lorshop.ru/product/1',
            'product_id': '12480',
            'new_description': '<article class="lsd-wrap"><p>Описание</p></article>',
        }]

        fake_driver = MagicMock()
        with patch(f'{MODULE}.site_database_engine', return_value=MagicMock()), \
             patch(f'{MODULE}.fetch_insert_candidates', return_value=candidates), \
             patch(f'{MODULE}.update_description_status', return_value=1) as update_mock, \
             patch(f'{MODULE}.LORSHOP_LOGIN', 'login'), \
             patch(f'{MODULE}.LORSHOP_PASSWORD', 'password'), \
             patch(f'{MODULE}.LORSHOP_AUTHORIZATION_PAGE', 'https://lorshop.ru/bitrix/admin/'), \
             patch(f'{MODULE}.login') as login_mock, \
             patch(f'{MODULE}._insert_product') as insert_mock:
            result = run_product_description_insert(
                site_config=SITE_CONFIG,
                driver_factory=lambda: fake_driver,
            )

        self.assertEqual(result['processed_count'], 1)
        self.assertEqual(result['error_count'], 0)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(update_mock.call_count, 1)
        self.assertEqual(login_mock.call_count, 1)
        self.assertEqual(insert_mock.call_count, 1)
        fake_driver.quit.assert_called_once()

    def test_requires_site_config(self) -> None:
        with patch(f'{MODULE}.LORSHOP_LOGIN', 'login'), \
             patch(f'{MODULE}.LORSHOP_PASSWORD', 'password'), \
             patch(f'{MODULE}.LORSHOP_AUTHORIZATION_PAGE', 'https://lorshop.ru/bitrix/admin/'):
            with self.assertRaises(ValueError):
                run_product_description_insert()

    def test_requires_credentials(self) -> None:
        with patch(f'{MODULE}.LORSHOP_LOGIN', ''), \
             patch(f'{MODULE}.LORSHOP_PASSWORD', 'password'), \
             patch(f'{MODULE}.LORSHOP_AUTHORIZATION_PAGE', 'https://lorshop.ru/bitrix/admin/'):
            with self.assertRaises(RuntimeError):
                run_product_description_insert(site_config=SITE_CONFIG)


if __name__ == '__main__':
    unittest.main()
