"""Получение данных со страницы товара: парсинг полей и сохранение в базу сайта."""

from scenarios.product_page_parser.product_page_parser import (
    ProductPageParserResult,
    ProductPageParserStopped,
    run_product_page_parser,
)

__all__ = [
    'ProductPageParserResult',
    'ProductPageParserStopped',
    'run_product_page_parser',
]
