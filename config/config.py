import os
from dotenv import load_dotenv

load_dotenv()

XMLRIVER_USER = os.getenv("XMLRIVER_USER", "").strip()
XMLRIVER_KEY = os.getenv("XMLRIVER_KEY", "").strip()
VILMED_LOGIN = os.getenv("VILMED_LOGIN", "").strip()
VILMED_PASSWORD = os.getenv("VILMED_PASSWORD", "")
LORSHOP_AUTHORIZATION_PAGE = os.getenv("LORSHOP_AUTHORIZATION_PAGE", "").strip()
LORSHOP_LOGIN = os.getenv("LORSHOP_LOGIN", "").strip()
LORSHOP_PASSWORD = os.getenv("LORSHOP_PASSWORD", "")
GNKMED_AUTHORIZATION_PAGE = os.getenv("GNKMED_AUTHORIZATION_PAGE", "").strip()
GNKMED_LOGIN = os.getenv("GNKMED_LOGIN", "").strip()
GNKMED_PASSWORD = os.getenv("GNKMED_PASSWORD", "")
RIESTER_AUTHORIZATION_PAGE = os.getenv("RIESTER_AUTHORIZATION_PAGE", "").strip()
RIESTER_LOGIN = os.getenv("RIESTER_LOGIN", "").strip()
RIESTER_PASSWORD = os.getenv("RIESTER_PASSWORD", "")


def get_database_url() -> str | None:
    """Читает адрес базы из окружения, не выводя его в журналы."""
    return os.getenv("DATABASE_URL", "").strip() or None


HEADERS = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3',
            'Connection': 'keep-alive',
        }

SITE_CONFIGS = {
    'almamed': {
        'domain': 'almamed.su',
        'category_name': '.title_h1.category-name',
        'products_list': 'ul.product-list',
        'product_card': 'li[itemtype="https://schema.org/Product"]',
        'product_url': 'span[itemprop="name"] a',
        'product_name': 'h1 span[itemprop="name"]',
        'product_desc': 'div[itemprop="description"]',
        # Логика извлечения ID по доменам находится в scenarios/product_anons_maker/get_product_id.py.
        'product_id': 'input[name="product_id"]',
        'product_id_attribute': 'value',
        'product_id_pattern': '',
        'product_content': 'div#page-content',
    },
    'lorshop': {
        'domain': 'lorshop.ru',
        'contact_email': 'info@lorshop.ru',
        'category_name': 'h1.title',
        'products_list': 'div.goods__list',
        'product_card': 'div.goods__item',
        'product_url': 'a.goods__name',
        'product_name': 'h1.title',
        'product_desc': 'div.goods__text',
        # Логика извлечения ID по доменам находится в scenarios/product_anons_maker/get_product_id.py.
        'product_id': 'a.cart__basket',
        'product_id_attribute': '',
        'product_id_pattern': r'addToBasket2\(\s*(\d+)',
        'product_content': 'div.main.overflow-hidden',
        # Селекторы сбора данных со страницы товара.
        'product_article': 'p.article',
        'product_price': 'div.cart__content div.cart__price',
        'product_tabs': 'div.tabs',
        'product_tabs_nav': 'a.tabs__nav',
        'product_tabs_content': 'div.tabs__content.text',
        'recommended_products': 'ul.goods__slider',
        # Селекторы и шаблон вставки описания в административную панель Bitrix.
        'input_login': 'input[name="USER_LOGIN"]',
        'input_password': 'input[name="USER_PASSWORD"]',
        'button_login': 'input[name="Login"]',
        'template_edit_product_page': (
            'https://lorshop.ru/bitrix/admin/iblock_element_edit.php?'
            'IBLOCK_ID=33&type=1c_catalog&lang=ru&ID={product_id}&find_section_section=-1&WF=Y'
        ),
        'detail_tab': 'span[title="Детальная информация ( Ctrl+Alt+Q ) "]',
        'html_mode': '#bxed_DETAIL_TEXT_html',
        'html_textarea': 'textarea#bxed_DETAIL_TEXT',
        'save': 'input#save',
        # Параметры менеджера ссылок: база и таблицы хранения, признак типа по числу слэшей.
        'database_name': 'lorshop_db',
        'categories_table': 'lorshop_categories',
        'products_table': 'lorshop_products',
        'category_slash_count': 5,
        'product_slash_count': 6,
    },
    'gnkmed': {
        'domain': 'gnkmed.ru',
        'contact_email': 'info@gnkmed.ru',
        'category_name': 'h1.title',
        'products_list': 'div.goods__list',
        'product_card': 'div.goods__item',
        'product_url': 'a.goods__name',
        'product_name': 'h1.title',
        'product_desc': 'div.goods__text',
        # Логика извлечения ID по доменам находится в scenarios/product_anons_maker/get_product_id.py.
        'product_id': 'a.cart__basket',
        'product_id_attribute': '',
        'product_id_pattern': r'addToBasket2\(\s*(\d+)',
        'product_content': 'div.main.overflow-hidden',
        # Селекторы сбора данных со страницы товара.
        'product_article': 'p.article',
        'product_price': 'div.cart__content div.cart__price',
        'product_tabs': 'div.tabs',
        'product_tabs_nav': 'a.tabs__nav',
        'product_tabs_content': 'div.tabs__content.text',
        'recommended_products': 'ul.goods__slider',
        # Селекторы и шаблон вставки описания в административную панель Bitrix.
        'input_login': 'input[name="USER_LOGIN"]',
        'input_password': 'input[name="USER_PASSWORD"]',
        'button_login': 'input[name="Login"]',
        'template_edit_product_page': (
            'https://gnkmed.ru/bitrix/admin/iblock_element_edit.php?'
            'IBLOCK_ID=33&type=1c_catalog&lang=ru&ID={product_id}&find_section_section=-1&WF=Y'
        ),
        'detail_tab': 'span[title="Детальная информация ( Ctrl+Alt+Q ) "]',
        'html_mode': '#bxed_DETAIL_TEXT_html',
        'html_textarea': 'textarea#bxed_DETAIL_TEXT',
        'save': 'input#save',
        # Параметры менеджера ссылок: база и таблицы хранения, признак типа по числу слэшей.
        'database_name': 'gnkmed_db',
        'categories_table': 'gnkmed_categories',
        'products_table': 'gnkmed_products',
        'category_slash_count': 5,
        'product_slash_count': 6,
    },
    'riester': {
        'domain': 'riester.su',
        'contact_email': 'info@riester.su',
        'category_name': 'h1.title',
        'products_list': 'div.goods__list',
        'product_card': 'div.goods__item',
        'product_url': 'a.goods__name',
        'product_name': 'h1.title',
        'product_desc': 'div.goods__text',
        # Логика извлечения ID по доменам находится в scenarios/product_anons_maker/get_product_id.py.
        'product_id': 'a.cart__basket',
        'product_id_attribute': '',
        'product_id_pattern': r'addToBasket2\(\s*(\d+)',
        'product_content': 'div.main.overflow-hidden',
        # Селекторы сбора данных со страницы товара.
        'product_article': 'p.article',
        'product_price': 'div.cart__content div.cart__price',
        'product_tabs': 'div.tabs',
        'product_tabs_nav': 'a.tabs__nav',
        'product_tabs_content': 'div.tabs__content.text',
        'recommended_products': 'ul.goods__slider',
        # Селекторы и шаблон вставки описания в административную панель Bitrix.
        'input_login': 'input[name="USER_LOGIN"]',
        'input_password': 'input[name="USER_PASSWORD"]',
        'button_login': 'input[name="Login"]',
        'template_edit_product_page': (
            'https://riester.su/bitrix/admin/iblock_element_edit.php?'
            'IBLOCK_ID=33&type=1c_catalog&lang=ru&ID={product_id}&find_section_section=-1&WF=Y'
        ),
        'detail_tab': 'span[title="Детальная информация ( Ctrl+Alt+Q ) "]',
        'html_mode': '#bxed_DETAIL_TEXT_html',
        'html_textarea': 'textarea#bxed_DETAIL_TEXT',
        'save': 'input#save',
        # Параметры менеджера ссылок: база и таблицы хранения, признак типа по числу слэшей.
        'database_name': 'riester_db',
        'categories_table': 'riester_categories',
        'products_table': 'riester_products',
        'category_slash_count': 5,
        'product_slash_count': 6,
    }
}

CONFIG_LINK_SELECTION_BAR_TAGS = {
            'almamed' : {
                            'domain_full_name' : 'https://almamed.su',
                            'path_cat' : '/category/',
                            'breadcrumbs_item' : '.breadcrumbs-plugin__item__label',
                            'h1' : '.title_h1.category-name',
                            'left_bar_tags' : '.tags-params-sidebar a',
                            'up_bar_tags' : '.tag-slider a',
                            'search_link_pattern' : '/search/',
                            'product_item' : 'ul.product-list a',    
                        },
            'vilmed' :  {
                            'domain_full_name' : 'https://vilmed.ru',
                            'path_cat' : '/catalog/',
                            'breadcrumbs_item' : '.breadcrumb__title',
                            'h1' : '#pagetitle',
                            'left_bar_tags' : '.tag_menu a',
                            'up_bar_tags' : '.tag-slider a',
                            'search_link_pattern' : r'/catalog/\?q=',
                            'product_item' : '#catalog a',
                            'submit_param' : '&submit=Найти'
                        },
            'gnkmed' :  {
                            'domain_full_name' : 'https://gnkmed.ru',
                            'path_cat' : '/catalog/',
                            'breadcrumbs_item' : 'li.breadcrumb__item:not(:first-child) span',
                            'h1' : 'h1.title',
                            'up_bar_tags' : '.tag-slider a',
                            'search_link_pattern' : r'/search/\?q=',
                            'product_item' : '.goods__list a.goods__name',
                            'links_type' : 'nested'
                        },
            'lorshop' : {
                            'domain_full_name' : 'https://lorshop.ru',
                            'path_cat' : '/catalog/',
                            'breadcrumbs_item' : 'li.breadcrumb__item:not(:first-child) span',
                            'h1' : 'h1.title',
                            'up_bar_tags' : '.tag-slider a',
                            'search_link_pattern' : r'/search/\?q=',
                            'product_item' : '.goods__list a.goods__name',
                            'links_type' : 'nested'
                        },
            'riester' : {
                            'domain_full_name' : 'https://riester.su',
                            'path_cat' : '/catalog/',
                            'breadcrumbs_item' : 'li.breadcrumb__item:not(:first-child) span',
                            'h1' : 'h1.title',
                            'up_bar_tags' : '.tag-slider a',
                            'search_link_pattern' : r'/search/\?q=',
                            'product_item' : '.goods__list a.goods__name',
                            'links_type' : 'nested'
                        }
}

CONFIG_YANDEX_LOUD_API = {
    'folder' : os.getenv('YANDEX_CLOUD_FOLDER_ID', ''),
    'api_key' : os.getenv('YANDEX_CLOUD_API_KEY', ''),
    'model' : os.getenv('YANDEX_CLOUD_MODEL', 'deepseek-v4-flash/latest')
}

RELEVANCE_AGGREGATOR_DOMAINS = [
    'megamarket.ru', '2gis.ru', 'aliexpress.com', 'AliExpress.ru', 'auto.ru',
    'avito.ru', 'm.avito.ru', 'banki.ru', 'beru.ru', 'blizko.ru', 'cataloxy.ru',
    'deal.by', 'domclick.ru', 'dzen.ru', 'ebay.com', 'edadeal.ru', 'e-katalog.ru',
    'hh.ru', 'instagram.com', 'irecommend.ru', 'irr.ru', 'leroymerlin.ru',
    'market.yandex.ru', 'translate.yandex.ru', 'mvideo.ru', 'onliner.by',
    'otzovik.com', 'ozon.ru', 'pandao.ru', 'price.ru', 'prodoctorov.ru', 'profi.ru',
    'pulscen.ru', 'quto.ru', 'rambler.ru', 'regmarkets.ru', 'satom.ru', 'shop.by',
    'sravni.ru', 'tiu.ru', 'toshop.ru', 'wikipedia.org', 'ru.wikipedia.org',
    'wildberries.ru', 'yandex.ru', 'yell.ru', 'zoon.ru', 'uslugi.yandex.ru',
    'www.youtube.com', 'youtube.com',
]

RELEVANCE_EXCLUDED_WORDS = [
    'руб', 'арт', 'еще', 'ооо', 'так', 'я', 'мы', 'ты', 'вы', 'он', 'она', 'оно',
    'они', 'себя', 'мой', 'твой', 'ваш', 'наш', 'свой', 'его', 'ее', 'их', 'это',
    'тот', 'этот', 'такой', 'таков', 'столько', 'весь', 'всякий', 'сам', 'самый', 'к',
]

VILMED_INSERT_PRODUCT_DESCRIPTION = {
    'login_url': 'https://vilmed.ru/bitrix/admin/index.php#authorize',
    'edit_url_template': (
        'https://vilmed.ru/bitrix/admin/iblock_element_edit.php?'
        'IBLOCK_ID=24&type=catalog&lang=ru&ID={product_id}&find_section_section=-1&WF=Y'
    ),
    'selectors': {
        'login': 'input[name="USER_LOGIN"]',
        'password': 'input[name="USER_PASSWORD"]',
        'login_submit': 'input[name="Login"]',
        'detail_tab': 'span[title="Детальная информация ( Ctrl+Alt+Q ) "]',
        'html_mode': '#bxed_DETAIL_TEXT_html',
        'html_textarea': 'textarea#bxed_DETAIL_TEXT',
        'save': 'input#save',
        'save_success': 'div.adm-info-message',
        'save_error': 'div.adm-info-message-red, .adm-input-error',
    },
    'wait_timeout_seconds': 60,
    'between_products_delay_seconds': 1.5,
    'after_text_entry_delay_seconds': 3.0,
}
