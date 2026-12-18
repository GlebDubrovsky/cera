"""Сценарий «Генерация описания»: HTML-описание товара по отобранным словам."""

from scenarios.product_description.product_description import (
    ProductDescriptionResult,
    ProductDescriptionStopped,
    run_product_description,
)

__all__ = [
    'ProductDescriptionResult',
    'ProductDescriptionStopped',
    'run_product_description',
]
