"""Офлайн-проверки универсального сценария «Получение данных со страницы»."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.product_page_parser import run_product_page_parser
from scenarios.product_page_parser.product_page_parser import _extract_fields
from shared.page_content import PageFetchError

SITE_CONFIG = {
    'domain': 'lorshop.ru',
    'database_name': 'lorshop_db',
    'products_table': 'lorshop_products',
    'product_id': 'a.cart__basket',
    'product_id_pattern': r'addToBasket2\(\s*(\d+)',
    'product_name': 'h1.title',
    'product_article': 'p.article',
    'product_price': 'div.cart__content div.cart__price',
    'product_tabs': 'div.tabs',
    'product_tabs_nav': 'a.tabs__nav',
    'product_tabs_content': 'div.tabs__content.text',
    'recommended_products': 'ul.goods__slider',
}

PRODUCT_HTML = """<html><body>
<h1 class="title">Аудиометр АТ-235</h1>
<p class="article">АРТ-123</p>
<div class="cart__content"><div class="cart__price">123 456 ₽</div></div>
<a class="cart__basket" onclick="addToBasket2(12480, 1, this);">Купить</a>
<div class="tabs">
  <a href="#" class="tabs__nav active">Описание</a>
  <div class="tabs__content text"><p>Текст описания.</p></div>
  <a href="#" class="tabs__nav">Характеристики</a>
  <div class="tabs__content text"><table><tr><td>Бренд</td><td>X</td></tr></table></div>
  <a href="#" class="tabs__nav">Комплектация</a>
  <div class="tabs__content text">Комплект</div>
</div>
<ul class="goods__slider"><li><a href="/p1">Товар 1</a></li></ul>
</body></html>"""


class FakeEngine:
    """Подменяет SQLAlchemy-движок: connect и транзакции ничего не делают."""

    def __init__(self) -> None:
        self.disposed = False

    def connect(self):
        return _FakeConnection()

    def begin(self):
        return _FakeConnection()

    def dispose(self) -> None:
        self.disposed = True


class _FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class ProductPageParserFieldTests(unittest.TestCase):
    def test_extracts_tabs_by_label(self) -> None:
        fields = _extract_fields(PRODUCT_HTML, SITE_CONFIG)

        self.assertEqual(fields['product_id'], '12480')
        self.assertEqual(fields['product_name'], 'Аудиометр АТ-235')
        self.assertEqual(fields['article'], 'АРТ-123')
        self.assertEqual(fields['price'], '123 456 ₽')
        self.assertIn('Текст описания.', fields['description'])
        self.assertIn('<table', fields['specifications'])
        self.assertEqual(fields['package'], 'Комплект')
        self.assertIn('<li>', fields['recommended'])


class ProductPageParserTests(unittest.TestCase):
    def test_saves_fields_for_each_product(self) -> None:
        with patch('scenarios.product_page_parser.product_page_parser.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_page_parser.product_page_parser.fetch_unparsed_product_urls', return_value=['https://lorshop.ru/p/']), \
             patch('scenarios.product_page_parser.product_page_parser._request_page', return_value=PRODUCT_HTML), \
             patch('scenarios.product_page_parser.product_page_parser.update_product_data') as update_mock, \
             patch('scenarios.product_page_parser.product_page_parser._sleep_between_iterations'):
            result = run_product_page_parser(site_config=SITE_CONFIG)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.saved, 1)
        self.assertEqual(result.failed, 0)
        update_mock.assert_called_once()

    def test_failed_page_does_not_abort_batch(self) -> None:
        with patch('scenarios.product_page_parser.product_page_parser.site_database_engine', return_value=FakeEngine()), \
             patch('scenarios.product_page_parser.product_page_parser.fetch_unparsed_product_urls', return_value=['https://lorshop.ru/p/']), \
             patch('scenarios.product_page_parser.product_page_parser._request_page', side_effect=PageFetchError('ошибка')), \
             patch('scenarios.product_page_parser.product_page_parser.update_product_data') as update_mock, \
             patch('scenarios.product_page_parser.product_page_parser._sleep_between_iterations'):
            result = run_product_page_parser(site_config=SITE_CONFIG)

        self.assertEqual(result.processed, 1)
        self.assertEqual(result.saved, 0)
        self.assertEqual(result.failed, 1)
        update_mock.assert_not_called()

    def test_requires_site_config(self) -> None:
        with self.assertRaises(ValueError):
            run_product_page_parser()


if __name__ == '__main__':
    unittest.main()
