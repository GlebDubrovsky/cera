"""Сценарий анализа релевантности по поисковой выдаче."""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from urllib.parse import urlsplit, urlunsplit
from typing import Any

from config.config import RELEVANCE_AGGREGATOR_DOMAINS
from modules.relevance_analyzer import RelevanceInputError, run_analysis
from modules.relevance_analyzer.relevance import Relevance
from modules.relevance_analyzer.service import validate_config
from modules.xmlriver.locations import is_valid_location
from modules.xmlriver.service import run_module

MIN_COMPETITORS = 5
_SEARCH_MODULES = {"yandex": "serp", "google": "google_serp"}
_AGGREGATOR_HOSTS = tuple(domain.casefold().strip(".") for domain in RELEVANCE_AGGREGATOR_DOMAINS)


class RelevanceSERPInputError(ValueError):
    """Параметры поиска конкурентов не соответствуют контракту сценария."""


class RelevanceSERPError(RuntimeError):
    """По выдаче недостаточно сайтов для анализа релевантности."""


def _canonical_url(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 2048 or any(char.isspace() for char in value):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    hostname = parsed.hostname
    if parsed.scheme.casefold() not in {"http", "https"} or not hostname or parsed.username or parsed.password:
        return None
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        return None
    if port is not None and not 1 <= port <= 65535:
        return None

    scheme = parsed.scheme.casefold()
    host = hostname.casefold().rstrip(".")
    if ":" in host:
        host = f"[{host}]"
    if port is not None and not (scheme == "http" and port == 80 or scheme == "https" and port == 443):
        host = f"{host}:{port}"
    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    return urlunsplit((scheme, host, path, parsed.query, ""))


def _is_aggregator(url: str) -> bool:
    hostname = (urlsplit(url).hostname or "").casefold().rstrip(".")
    return any(hostname == domain or hostname.endswith(f".{domain}") for domain in _AGGREGATOR_HOSTS)


def _filter_competitors(results: object, target_url: str) -> list[str]:
    if not isinstance(results, list):
        return []
    target = _canonical_url(target_url)
    sites: list[str] = []
    seen: set[str] = set()
    for item in results:
        raw_url = item.get("url") if isinstance(item, Mapping) else None
        canonical = _canonical_url(raw_url)
        if canonical is None or canonical == target or _is_aggregator(canonical) or canonical in seen:
            continue
        seen.add(canonical)
        sites.append(canonical)
    return sites


def run_relevance_from_serp(
    config: Mapping[str, Any],
    *,
    search_engine: str,
    location_code: int,
    top_n: int = 10,
) -> Relevance:
    """Получает конкурентов из XMLRiver и передаёт их анализатору релевантности.

    ``config`` принимает ``link``, ``phrase``, ``separator``, ``conjunctions`` и
    ``list_words``. Региональный каталог выбирается для указанного поисковика.
    Принимаются частичные выдачи, если после фильтрации осталось не менее пяти URL.
    """
    if not isinstance(config, Mapping):
        raise RelevanceSERPInputError("Ожидалась конфигурация анализа.")
    module_id = _SEARCH_MODULES.get(search_engine) if isinstance(search_engine, str) else None
    if module_id is None:
        raise RelevanceSERPInputError("Выбери поисковую систему Yandex или Google.")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n not in {10, 20, 30}:
        raise RelevanceSERPInputError("Количество результатов должно быть 10, 20 или 30.")
    if isinstance(location_code, bool) or not isinstance(location_code, int) or not is_valid_location(module_id, location_code):
        raise RelevanceSERPInputError("Выбранный регион отсутствует в справочнике поисковой системы.")

    phrase = config.get("phrase")
    if not isinstance(phrase, str) or not phrase.strip():
        raise RelevanceSERPInputError("Укажи ключевую фразу для поиска конкурентов.")
    link = config.get("link")
    placeholder_site = "https://relevance-validation.invalid/"
    if _canonical_url(link) == placeholder_site:
        placeholder_site = "https://relevance-validation.invalid/placeholder"
    try:
        normalized_config = validate_config({**config, "sites": [placeholder_site]})
    except RelevanceInputError:
        raise
    normalized_config["phrase"] = phrase.strip()

    print(
        f"[RELEVANCE_SERP][START][SUCCESS] Поиск конкурентов: система {search_engine}, TOP {top_n}.",
        flush=True,
    )
    serp_result = run_module(module_id, [phrase.strip()], top_n=top_n, location_code=location_code)
    candidates: object = []
    if serp_result and isinstance(serp_result[0], Mapping):
        candidates = serp_result[0].get("results", [])
    sites = _filter_competitors(candidates, normalized_config["link"])
    if len(sites) < MIN_COMPETITORS:
        print(
            f"[RELEVANCE_SERP][FILTER][FAILURE] После фильтрации осталось сайтов: {len(sites)}.",
            flush=True,
        )
        raise RelevanceSERPError(
            f"После фильтрации найдено {len(sites)} сайтов-конкурентов; для анализа нужно не менее {MIN_COMPETITORS}."
        )

    normalized_config["sites"] = sites
    print(
        f"[RELEVANCE_SERP][FILTER][SUCCESS] Для анализа отобрано сайтов: {len(sites)}.",
        flush=True,
    )
    return run_analysis(normalized_config)


__all__ = ["RelevanceSERPError", "RelevanceSERPInputError", "run_relevance_from_serp"]
