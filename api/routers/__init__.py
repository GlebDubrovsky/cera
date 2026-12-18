"""Route aggregation for the FastAPI application."""

from fastapi import APIRouter

from api.routers.pages import router as pages_router
from api.routers.system import router as system_router
from api.routers.site_tools import router as site_tools_router
from api.routers.vilmed import router as vilmed_router
from api.routers.xmlriver import router as xmlriver_router
from api.routers.relevance_analyzer import router as relevance_analyzer_router
from api.routers.openai_api import router as openai_api_router
from api.routers.xmlstock import router as xmlstock_router
from api.routers.auto_news_meta_tags import router as auto_news_meta_tags_router
from api.routers.product_anons_maker import router as product_anons_maker_router
from api.routers.category_text_maker import router as category_text_maker_router
from api.routers.canvas_structure import router as canvas_structure_router
from api.routers.link_manager import router as link_manager_router
from api.routers.link_checker import router as link_checker_router
from api.routers.product_page_parser import router as product_page_parser_router
from api.routers.product_keywords import router as product_keywords_router
from api.routers.product_serp import router as product_serp_router
from api.routers.product_relevance import router as product_relevance_router
from api.routers.product_words_selection import router as product_words_selection_router
from api.routers.product_description import router as product_description_router
from api.routers.product_description_insert import router as product_description_insert_router

router = APIRouter()
router.include_router(pages_router)
router.include_router(system_router)
router.include_router(site_tools_router)
router.include_router(xmlstock_router)
router.include_router(auto_news_meta_tags_router)
router.include_router(product_anons_maker_router)
router.include_router(category_text_maker_router)
router.include_router(canvas_structure_router)
router.include_router(link_manager_router)
router.include_router(link_checker_router)
router.include_router(product_page_parser_router)
router.include_router(product_keywords_router)
router.include_router(product_serp_router)
router.include_router(product_relevance_router)
router.include_router(product_words_selection_router)
router.include_router(product_description_router)
router.include_router(product_description_insert_router)
router.include_router(vilmed_router)
router.include_router(xmlriver_router)
router.include_router(relevance_analyzer_router)
router.include_router(openai_api_router)
