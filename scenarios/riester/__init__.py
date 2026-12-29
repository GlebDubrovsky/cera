"""Проектные сценарии для сайта riester.su."""

from .riester_product_anons_maker import run_riester_product_anons_maker
from .riester_category_text_maker import run_riester_category_text_maker
from .riester_link_manager import run_riester_link_manager
from .riester_link_checker import run_riester_link_checker
from .riester_product_page_parser import run_riester_product_page_parser
from .riester_product_keywords import run_riester_product_keywords
from .riester_product_serp import run_riester_product_serp
from .riester_product_relevance import run_riester_product_relevance
from .riester_product_words_selection import run_riester_product_words_selection
from .riester_product_description import run_riester_product_description
from .riester_product_description_insert import run_riester_product_description_insert

__all__ = [
    'run_riester_product_anons_maker',
    'run_riester_category_text_maker',
    'run_riester_link_manager',
    'run_riester_link_checker',
    'run_riester_product_page_parser',
    'run_riester_product_keywords',
    'run_riester_product_serp',
    'run_riester_product_relevance',
    'run_riester_product_words_selection',
    'run_riester_product_description',
    'run_riester_product_description_insert',
]
