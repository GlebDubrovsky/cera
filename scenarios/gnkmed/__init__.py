"""Проектные сценарии для сайта gnkmed.ru."""

from .gnkmed_product_anons_maker import run_gnkmed_product_anons_maker
from .gnkmed_category_text_maker import run_gnkmed_category_text_maker
from .gnkmed_link_manager import run_gnkmed_link_manager
from .gnkmed_link_checker import run_gnkmed_link_checker
from .gnkmed_product_page_parser import run_gnkmed_product_page_parser
from .gnkmed_product_keywords import run_gnkmed_product_keywords
from .gnkmed_product_serp import run_gnkmed_product_serp
from .gnkmed_product_relevance import run_gnkmed_product_relevance
from .gnkmed_product_words_selection import run_gnkmed_product_words_selection
from .gnkmed_product_description import run_gnkmed_product_description
from .gnkmed_product_description_insert import run_gnkmed_product_description_insert

__all__ = [
    'run_gnkmed_product_anons_maker',
    'run_gnkmed_category_text_maker',
    'run_gnkmed_link_manager',
    'run_gnkmed_link_checker',
    'run_gnkmed_product_page_parser',
    'run_gnkmed_product_keywords',
    'run_gnkmed_product_serp',
    'run_gnkmed_product_relevance',
    'run_gnkmed_product_words_selection',
    'run_gnkmed_product_description',
    'run_gnkmed_product_description_insert',
]
