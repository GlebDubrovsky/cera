"""Сценарий «Ключевая фраза»: генерация primary keyword для товаров."""

from .product_keywords import (
    ProductKeywordsResult,
    ProductKeywordsStopped,
    run_product_keywords,
)

__all__ = [
    'ProductKeywordsResult',
    'ProductKeywordsStopped',
    'run_product_keywords',
]
