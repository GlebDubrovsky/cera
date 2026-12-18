"""Сценарий «Вставка описания» в административную панель сайта."""

from .product_description_insert import (
    ProductDescriptionInsertStopped,
    run_product_description_insert,
)

__all__ = ['ProductDescriptionInsertStopped', 'run_product_description_insert']
