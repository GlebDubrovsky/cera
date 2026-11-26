"""Описания и проверка детальных параметров операций XMLRiver."""

from __future__ import annotations

import re
from calendar import monthrange
from copy import deepcopy
from datetime import date, datetime
from typing import Any, Mapping

from modules.xmlriver.locations import get_locations


def _choices(*values: tuple[str, str]) -> list[dict[str, str]]:
    return [{"value": value, "label": label} for value, label in values]


def _field(key: str, label: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "kind": kind, **extra}


_DEVICE_WORDSTAT = _choices(
    ("desktop", "Компьютер"), ("phone", "Телефон"), ("tablet", "Планшет")
)
_DEVICE_SERP = _choices(
    ("desktop", "Компьютер"), ("tablet", "Планшет"), ("mobile", "Мобильное устройство")
)
_OS = _choices(("ios", "iOS"), ("android", "Android"))
_BOOLEAN = _choices(("1", "Включить"), ("0", "Выключить"))

_PARAMETER_FIELDS: dict[str, list[dict[str, Any]]] = {
    "frequency": [
        _field("device", "Устройства", "multiselect", options=_DEVICE_WORDSTAT),
        _field("period", "Группировка периода", "select", options=_choices(
            ("month", "По месяцам"), ("week", "По неделям"), ("day", "По дням")
        )),
        _field("start", "Начало периода", "text", placeholder="дд.мм.гггг"),
        _field("end", "Конец периода", "text", placeholder="дд.мм.гггг"),
    ],
    "popular": [
        _field("device", "Устройства", "multiselect", options=_DEVICE_WORDSTAT),
    ],
    "serp": [
        _field("lang", "Язык Яндекса", "text", placeholder="ru"),
        _field("domain", "Домен Яндекса", "select", options=_choices(
            ("ru", "ru"), ("com", "com"), ("ua", "ua"), ("com.tr", "com.tr"),
            ("by", "by"), ("kz", "kz"),
        )),
        _field("device", "Устройство", "select", options=_DEVICE_SERP),
        _field("os", "Операционная система", "select", options=_OS, depends_on={"device": "mobile"}),
        _field("filter", "Скрывать похожие результаты", "select", options=_BOOLEAN),
        _field("within", "Период выдачи", "select", options=_choices(
            ("77", "Сутки"), ("1", "Две недели"), ("2", "Месяц"), ("0", "Весь период")
        )),
        _field("highlights", "Подсветка ключевых слов", "select", options=_BOOLEAN),
    ],
    "google_serp": [
        _field("lr", "Язык Google", "text", placeholder="RU"),
        _field("domain", "Код домена Google", "text", placeholder="Код из справочника XMLRiver"),
        _field("device", "Устройство", "select", options=_DEVICE_SERP),
        _field("os", "Операционная система", "select", options=_OS, depends_on={"device": "mobile"}),
        _field("filter", "Скрывать похожие результаты", "select", options=_BOOLEAN),
        _field("nfpr", "Не исправлять запрос", "select", options=_BOOLEAN),
        _field("tbs", "Ограничение по периоду", "text", placeholder="qdr:d или cdr:1,cd_min:MM/DD/YYYY,cd_max:MM/DD/YYYY"),
        _field("highlights", "Подсветка ключевых слов", "select", options=_BOOLEAN),
    ],
}


_LOCATION_LABELS = {
    "frequency": "Регион Wordstat",
    "popular": "Регион Wordstat",
    "serp": "Регион Яндекса",
    "google_serp": "Локация Google",
}
_LOCATION_ROOTS = {"frequency": 225, "popular": 225, "serp": 225, "google_serp": 2643}


def get_module_options(module_id: str) -> dict[str, Any]:
    """Return safe UI metadata and the provider's complete Russian location list."""
    if module_id not in _PARAMETER_FIELDS:
        raise ValueError("Неизвестный модуль XMLRiver.")
    fields = [_field(
        "location_code", _LOCATION_LABELS[module_id], "location",
        default=_LOCATION_ROOTS[module_id],
    )]
    fields.extend(deepcopy(_PARAMETER_FIELDS[module_id]))
    return {"module_id": module_id, "fields": fields, "locations": get_locations(module_id)}


def normalize_settings(module_id: str, settings: Mapping[str, Any] | None) -> dict[str, str]:
    """Validate explicit per-operation overrides and map them to XMLRiver values."""
    if settings is None:
        return {}
    if not isinstance(settings, Mapping):
        raise ValueError("Детальные настройки должны быть объектом параметров.")
    if module_id not in _PARAMETER_FIELDS:
        raise ValueError("Неизвестный модуль XMLRiver.")

    fields = {field["key"]: field for field in _PARAMETER_FIELDS[module_id]}
    unknown = set(settings) - set(fields)
    if unknown:
        raise ValueError("Для выбранного модуля передан неподдерживаемый параметр.")

    normalized: dict[str, str] = {}
    for key, raw_value in settings.items():
        if raw_value is None or raw_value == "":
            continue
        field = fields[key]
        if field["kind"] == "multiselect":
            if isinstance(raw_value, str):
                values = [part.strip() for part in raw_value.split(",") if part.strip()]
            elif isinstance(raw_value, (list, tuple)):
                values = [str(value) for value in raw_value if str(value)]
            else:
                raise ValueError(f"Некорректное значение параметра {key}.")
            allowed = {option["value"] for option in field["options"]}
            if not values or any(value not in allowed for value in values):
                raise ValueError(f"Недопустимое значение параметра {key}.")
            normalized[key] = ",".join(dict.fromkeys(values))
            continue

        value = str(raw_value).strip()
        allowed_values = {option["value"] for option in field.get("options", [])}
        if allowed_values and value not in allowed_values:
            raise ValueError(f"Недопустимое значение параметра {key}.")
        if key == "lang" and not re.fullmatch(r"[a-zA-Z]{2,3}", value):
            raise ValueError("Код языка должен состоять из 2–3 латинских букв.")
        if module_id == "google_serp" and key == "lr" and not re.fullmatch(r"[a-zA-Z0-9_-]{2,20}", value):
            raise ValueError("Некорректный код языка Google.")
        if module_id == "google_serp" and key == "domain" and not value.isdigit():
            raise ValueError("Код домена Google должен быть числовым.")
        if key in {"start", "end"}:
            try:
                datetime.strptime(value, "%d.%m.%Y")
            except ValueError as error:
                raise ValueError("Даты Wordstat должны быть в формате дд.мм.гггг.") from error
        if key == "tbs" and not _is_valid_tbs(value):
            raise ValueError("Некорректное ограничение периода Google.")
        normalized[key] = value

    _validate_wordstat_dates(normalized)
    _validate_mobile_os(normalized)
    return normalized


def _is_valid_tbs(value: str) -> bool:
    if re.fullmatch(r"qdr:[hdwmy]", value):
        return True
    match = re.fullmatch(
        r"cdr:1,cd_min:(\d{1,2}/\d{1,2}/\d{4}),cd_max:(\d{1,2}/\d{1,2}/\d{4})",
        value,
    )
    if not match:
        return False
    try:
        start = datetime.strptime(match.group(1), "%m/%d/%Y")
        end = datetime.strptime(match.group(2), "%m/%d/%Y")
    except ValueError:
        return False
    return start <= end


def _validate_wordstat_dates(settings: Mapping[str, str]) -> None:
    start_text = settings.get("start")
    end_text = settings.get("end")
    if bool(start_text) != bool(end_text):
        raise ValueError("Для периода Wordstat укажи обе даты: начало и конец.")
    if not start_text or not end_text:
        return
    period = settings.get("period")
    if not period:
        raise ValueError("Для дат Wordstat выбери группировку периода.")
    start = datetime.strptime(start_text, "%d.%m.%Y").date()
    end = datetime.strptime(end_text, "%d.%m.%Y").date()
    if start > end:
        raise ValueError("Начало периода Wordstat не может быть позже конца.")
    if period == "month":
        last_day = monthrange(end.year, end.month)[1]
        if start.day != 1 or end.day != last_day or (end.year - start.year) * 12 + end.month - start.month < 2:
            raise ValueError("Для месячной группировки Wordstat нужны минимум 3 полных месяца.")
    elif period == "week":
        if start.weekday() != 0 or end.weekday() != 6 or (end - start).days < 20:
            raise ValueError("Для недельной группировки нужны минимум 3 полные недели.")
    elif period == "day":
        if (end - start).days < 2 or end == date.today():
            raise ValueError("Для дневной группировки нужны минимум 3 дня, конец не может быть сегодня.")


def _validate_mobile_os(settings: Mapping[str, str]) -> None:
    if "os" in settings and settings.get("device") not in (None, "mobile"):
        raise ValueError("Операционную систему можно указать только для мобильного устройства.")
