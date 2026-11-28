"""Публичные функции сценария заполнения основного текста категории."""

from .category_text_maker import (
    CategoryTextMakerStopped,
    CategoryTextResult,
    run_category_text_maker,
)

__all__ = ['CategoryTextMakerStopped', 'CategoryTextResult', 'run_category_text_maker']
