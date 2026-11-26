"""Российские справочники геолокаций для API XMLRiver."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, TypedDict, cast


class Location(TypedDict, total=False):
    """Локация из одного из официальных справочников XMLRiver."""

    name: str
    code: int
    target_type: str


_CATALOG_PATH = Path(__file__).with_name("locations.json")
_LOCATION_SOURCE_BY_MODULE = {
    "frequency": "yandex",
    "popular": "yandex",
    "serp": "yandex",
    "google_serp": "google",
}
LOCATION_PARAMETER_BY_MODULE = {
    "frequency": "regions",
    "popular": "regions",
    "serp": "lr",
    "google_serp": "loc",
}


@lru_cache(maxsize=1)
def _load_catalog() -> dict[str, list[Location]]:
    with _CATALOG_PATH.open(encoding="utf-8") as catalog_file:
        return cast(dict[str, list[Location]], json.load(catalog_file))


def get_locations(module_id: str) -> list[Location]:
    """Return the complete provider location list applicable to a module."""
    try:
        source = _LOCATION_SOURCE_BY_MODULE[module_id]
    except KeyError as error:
        raise ValueError("Неизвестный модуль XMLRiver.") from error
    locations = [dict(location) for location in _load_catalog()[source]]
    return sorted(
        locations,
        key=lambda location: location["name"].casefold().replace("ё", "е"),
    )


def is_valid_location(module_id: str, location_code: int) -> bool:
    """Check that a code belongs to the module's Russia-only location list."""
    if isinstance(location_code, bool) or not isinstance(location_code, int):
        return False
    return any(location["code"] == location_code for location in get_locations(module_id))
