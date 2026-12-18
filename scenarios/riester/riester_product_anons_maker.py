"""Проектный сценарий подготовки товарных анонсов для сайта riester.su.

Сценарий не содержит собственной бизнес-логики парсинга и генерации: он получает
идентификаторы (селекторы и домен) сайта из ``config/config.py`` и запускает
универсальный движок ``scenarios.product_anons_maker.run_product_anons_maker``.
В дальнейшем здесь появятся проектные особенности, отличающие riester от других
сайтов.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

from config.config import SITE_CONFIGS
from modules.openai_api import CompletionOptions
from scenarios.product_anons_maker import ProductAnonsResult, run_product_anons_maker

RIESTER_SITE_CONFIG: Mapping[str, str] = SITE_CONFIGS['riester']


def run_riester_product_anons_maker(
    category_url: str,
    key_phrase: str,
    *,
    search_engine: str = 'yandex',
    location_code: int,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    provider_id: str | None = None,
    completion: CompletionOptions | None = None,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> ProductAnonsResult:
    """Запускает универсальный сценарий анонсов с профилем riester.su."""
    print('[RIESTER_PRODUCT_ANONS_MAKER][START][SUCCESS] Запуск проектного сценария riester.su.', flush=True)
    result = run_product_anons_maker(
        category_url,
        key_phrase,
        search_engine=search_engine,
        location_code=location_code,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        provider_id=provider_id,
        completion=completion,
        site_config=RIESTER_SITE_CONFIG,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    print(
        f'[RIESTER_PRODUCT_ANONS_MAKER][SUCCESS] Сценарий завершён; '
        f'анонсов подготовлено: {len(result.specifications)}.', flush=True,
    )
    return result
