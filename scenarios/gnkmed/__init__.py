"""Проектные сценарии для сайта gnkmed.ru."""

from .gnkmed_product_anons_maker import run_gnkmed_product_anons_maker
from .gnkmed_category_text_maker import run_gnkmed_category_text_maker
from .gnkmed_link_manager import run_gnkmed_link_manager
from .gnkmed_link_checker import run_gnkmed_link_checker

__all__ = [
    'run_gnkmed_product_anons_maker',
    'run_gnkmed_category_text_maker',
    'run_gnkmed_link_manager',
    'run_gnkmed_link_checker',
]
