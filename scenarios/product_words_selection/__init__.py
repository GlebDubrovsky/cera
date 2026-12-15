"""Сценарий «Отбор важных слов»: выбор слов для описания товара через нейросеть."""

from scenarios.product_words_selection.product_words_selection import (
    ProductWordsSelectionResult,
    ProductWordsSelectionStopped,
    run_product_words_selection,
)

__all__ = [
    'ProductWordsSelectionResult',
    'ProductWordsSelectionStopped',
    'run_product_words_selection',
]
