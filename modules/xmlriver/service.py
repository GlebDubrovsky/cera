"""Общий запуск XMLRiver-модулей для интерфейса и кодовых сценариев."""

from __future__ import annotations

from typing import Any, Literal, Mapping, Sequence

from config.config import XMLRIVER_KEY, XMLRIVER_USER
from modules.xmlriver.locations import LOCATION_PARAMETER_BY_MODULE, is_valid_location
from modules.xmlriver.options import normalize_settings
from modules.xmlriver.registry import get_module


class XMLRiverConfigurationError(RuntimeError):
    """Секреты интеграции не настроены в окружении приложения."""


def run_module(
    module_id: str,
    phrases: Sequence[str],
    *,
    top_n: int | None = None,
    frequency_mode: Literal["base", "both", "phrasal"] = "base",
    settings: Mapping[str, Any] | None = None,
    location_code: int | None = None,
    progress_callback: Any = None,
    stop_event: Any = None,
) -> list[dict[str, Any]]:
    """Запускает XMLRiver-модуль с необязательными настройками запроса.

    Если ``settings`` и ``location_code`` не заданы, XMLRiver использует
    сохранённые в кабинете параметры. Явные overrides проходят проверку,
    а код локации — сверку со справочником России для выбранного сервиса.

    ``progress_callback`` (необязательно) получает счётчики ``total_count``,
    ``processed_count`` и ``error_count`` по ходу обработки фраз, а
    ``stop_event`` прерывает перебор между фразами для вежливой остановки.
    """
    spec = get_module(module_id)
    if not phrases or any(not isinstance(phrase, str) or not phrase.strip() for phrase in phrases):
        raise ValueError("Список фраз должен содержать только непустые строки.")
    if not XMLRIVER_USER or not XMLRIVER_KEY:
        raise XMLRiverConfigurationError("Не настроены учётные данные XMLRiver в окружении приложения.")

    if module_id != "frequency" and frequency_mode != "base":
        raise ValueError("Режим частотности доступен только для модуля frequency.")
    request_settings = normalize_settings(module_id, settings)
    if location_code is not None:
        if not is_valid_location(module_id, location_code):
            raise ValueError("Код локации отсутствует в справочнике России для выбранного модуля.")
        request_settings[LOCATION_PARAMETER_BY_MODULE[module_id]] = str(location_code)
        if module_id == "google_serp":
            request_settings["country"] = "2643"

    arguments: dict[str, Any] = {
        "user_id": XMLRIVER_USER,
        "api_key": XMLRIVER_KEY,
        "settings": request_settings,
    }
    if progress_callback is not None:
        arguments["progress_callback"] = progress_callback
    if stop_event is not None:
        arguments["stop_event"] = stop_event
    if module_id == "frequency" and frequency_mode != "base":
        arguments["mode"] = frequency_mode
    if module_id in {"serp", "google_serp"}:
        default_top_n = 20 if module_id == "serp" else 10
        selected_top_n = default_top_n if top_n is None else top_n
        if selected_top_n not in {10, 20, 30}:
            raise ValueError("Количество результатов должно быть 10, 20 или 30.")
        arguments["top_n"] = selected_top_n

    print(f"[XMLRIVER][{module_id.upper()}][START] Запуск для {len(phrases)} фраз.", flush=True)
    results = spec.function(phrases, **arguments)
    print(f"[XMLRIVER][{module_id.upper()}][SUCCESS] Получено результатов: {len(results)}.", flush=True)
    return results
