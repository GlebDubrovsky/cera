"""Извлечение идентификатора товара по доменному формату страницы."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from config.config import SITE_CONFIGS


def get_product_id(product_url: str, product_content: str) -> str:
    """Возвращает ID товара из HTML-контента страницы по доменному формату.

    Для каждого домена способ извлечения задаётся в SITE_CONFIGS:
    либо значением атрибута элемента (product_id_attribute),
    либо регулярным выражением по HTML элемента (product_id_pattern).

    Args:
        product_url: Абсолютный URL страницы товара; домен выбирает формат извлечения.
        product_content: HTML-контент товара, содержащий доменный идентификатор.

    Returns:
        Найденный идентификатор товара.

    Raises:
        ValueError: Если домен не поддерживается или идентификатор не найден.
    """
    print("[PRODUCT_ANONS_MAKER][GET_PRODUCT_ID][START] Поиск идентификатора товара на странице.", flush=True)
    hostname = (urlsplit(product_url).hostname or "").casefold().removeprefix("www.")
    site_config = None
    for config in SITE_CONFIGS.values():
        if hostname == config['domain'] or hostname.endswith(f".{config['domain']}"):
            site_config = config
            break
    if site_config is None:
        print(
            f"[PRODUCT_ANONS_MAKER][GET_PRODUCT_ID][FAILURE] Для домена {hostname or 'пустой'} "
            "извлечение ID не настроено.", flush=True,
        )
        raise ValueError("Для этого домена извлечение ID товара не настроено.")

    document = BeautifulSoup(product_content, "html.parser")
    product_id_element = document.select_one(str(site_config['product_id']))
    product_id = ""
    if product_id_element is not None:
        id_pattern = str(site_config.get('product_id_pattern', '')).strip()
        if id_pattern:
            match = re.search(id_pattern, str(product_id_element))
            product_id = match.group(1).strip() if match else ""
        else:
            id_attribute = str(site_config.get('product_id_attribute', ''))
            product_id = str(product_id_element.get(id_attribute, "")).strip()
    if not product_id:
        print(
            "[PRODUCT_ANONS_MAKER][GET_PRODUCT_ID][FAILURE] На странице товара не найден ID.",
            flush=True,
        )
        raise ValueError("На странице товара не найден ID.")
    print(
        f"[PRODUCT_ANONS_MAKER][GET_PRODUCT_ID][SUCCESS] ID извлечён: {len(product_id)} символов.",
        flush=True,
    )
    return product_id


__all__ = ["get_product_id"]
