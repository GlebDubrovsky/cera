"""Извлечение идентификатора товара по доменному формату страницы."""

from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from config.config import CONFIG_PRODUCT_ANONS_MAKER


def get_product_id(product_url: str, product_content: str) -> str:
    """Возвращает ID товара ALMAMED из HTML-контента страницы.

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
    site_config = next(
        (config for config in CONFIG_PRODUCT_ANONS_MAKER.values()
         if hostname == config['domain'] or hostname.endswith(f".{config['domain']}")),
        None,
    )
    if site_config is None:
        print(
            f"[PRODUCT_ANONS_MAKER][GET_PRODUCT_ID][FAILURE] Для домена {hostname or 'пустой'} "
            "извлечение ID не настроено.", flush=True,
        )
        raise ValueError("Для этого домена извлечение ID товара не настроено.")

    document = BeautifulSoup(product_content, "html.parser")
    product_id_element = document.select_one(str(site_config['product_id']))
    id_attribute = str(site_config['product_id_attribute'])
    product_id = str(product_id_element.get(id_attribute, "")).strip() if product_id_element else ""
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
