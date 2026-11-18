"""Проверка URL товаров Vilmed и сохранение HTTP-статуса в таблицу.

Сценарий обходит каждую строку ``vilmed_description_products`` и использует
публичный модуль ``modules.site_tools.url_status_checker`` для проверки URL.
Результат каждой строки фиксируется отдельной транзакцией, чтобы уже готовые
статусы сохранялись и при последующей остановке пакета.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Literal

from sqlalchemy import Engine, text

from modules.site_tools.url_status_checker import (
    DEFAULT_ATTEMPTS,
    DEFAULT_PAUSE_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    URLStatusChecker,
)

TABLE_NAME = "vilmed_description_products"
RunMode = Literal["all", "errors", "empty"]

_COUNT_TOTAL = text(f"SELECT COUNT(*) FROM {TABLE_NAME}")
_SELECT_ROWS = text(
    f"SELECT row_id, url, url_status FROM {TABLE_NAME} ORDER BY row_id"
)
_UPDATE_STATUS = text(
    f"UPDATE {TABLE_NAME} SET url_status = :url_status WHERE row_id = :row_id"
)


def _http_status_code(value: Any) -> int | None:
    """Возвращает сохранённый HTTP-код; непустые метки кодом не считаются."""
    if value is None:
        return None
    try:
        status_code = int(str(value).strip())
    except ValueError:
        return None
    return status_code if 100 <= status_code <= 599 else None


def _is_error_status(value: Any) -> bool:
    """Выбирает только полученные HTTP-коды вне диапазона успешных 2xx."""
    status_code = _http_status_code(value)
    return status_code is not None and not 200 <= status_code < 300


def _is_empty_status(value: Any) -> bool:
    """Выбирает значения без сохранённого HTTP-кода, включая маркер ERROR."""
    return _http_status_code(value) is None


def run_vilmed_product_desc_check_links(
    engine: Engine,
    mode: RunMode = "all",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    attempts: int = DEFAULT_ATTEMPTS,
    pause_seconds: float = DEFAULT_PAUSE_SECONDS,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
    checker_factory: Callable[..., URLStatusChecker] = URLStatusChecker,
) -> dict[str, int | str]:
    """Проверяет ссылки построчно и обновляет только поле ``url_status``.

    ``all`` проверяет все строки; ``errors`` — строки с HTTP-кодом вне 2xx;
    ``empty`` — строки без сохранённого HTTP-кода. Полученный HTTP-код
    сохраняется как строка, а при отсутствии ответа записывается ``ERROR``.
    """
    if mode not in {"all", "errors", "empty"}:
        raise ValueError("Режим должен быть 'all', 'errors' или 'empty'.")

    cancellation = stop_event or threading.Event()
    report = progress_callback or (lambda **_: None)
    checker = checker_factory(
        timeout_seconds=timeout_seconds,
        attempts=attempts,
        pause_seconds=pause_seconds,
    )

    # Этап 1. Снимаем список строк до сетевых запросов: порядок по row_id делает
    # обработку и отображаемый прогресс стабильными в каждом запуске.
    with engine.connect() as connection:
        total_count = int(connection.execute(_COUNT_TOTAL).scalar_one())
        rows = connection.execute(_SELECT_ROWS).mappings().all()

    # Этап 2. Критерии режимов взаимоисключающие: ошибки требуют полученного
    # неуспешного HTTP-кода, а пустые статусы означают отсутствие такого кода.
    if mode == "all":
        candidates = rows
    elif mode == "errors":
        candidates = [row for row in rows if _is_error_status(row["url_status"])]
    else:
        candidates = [row for row in rows if _is_empty_status(row["url_status"])]
    candidate_count = len(candidates)
    processed_count = 0
    error_count = 0
    report(
        total_count=total_count,
        candidate_count=candidate_count,
        processed_count=processed_count,
        error_count=error_count,
        message=f"Подходящих строк: {candidate_count} из {total_count}.",
    )
    print(
        f"[VILMED_PRODUCT_DESC_CHECK_LINKS][START][INFO] "
        f"Режим: {mode}; строк к проверке: {candidate_count} из {total_count}; "
        f"таймаут: {timeout_seconds}; попыток: {attempts}; пауза: {pause_seconds} сек.",
        flush=True,
    )

    # Этап 3. Проверяем URL по очереди; сигнал остановки читается между ссылками,
    # чтобы не потерять уже полученный ответ и не начинать следующую проверку.
    for index, row in enumerate(candidates, start=1):
        if cancellation.is_set():
            print(
                f"[VILMED_PRODUCT_DESC_CHECK_LINKS][STOP][INFO] "
                f"Остановка перед строкой {index}/{candidate_count}.",
                flush=True,
            )
            break

        row_id = row["row_id"]
        processed_count += 1
        # ERROR — маркер только для случая, когда HTTP-код получить не удалось;
        # успешный ответ ниже заменит его фактическим числовым кодом.
        status_value = "ERROR"
        outcome = "FAILURE"
        try:
            url = row["url"]
            if not isinstance(url, str) or not url.strip():
                raise ValueError("URL отсутствует.")

            response = checker.check_url(url.strip())
            try:
                status_code = int(response.status_code)
            finally:
                response.close()
            status_value = str(status_code)
            is_http_error = not 200 <= status_code < 300
            outcome = "FAILURE" if is_http_error else "SUCCESS"
        except Exception as error:
            is_http_error = True
            print(
                f"[VILMED_PRODUCT_DESC_CHECK_LINKS][REQUEST][FAILURE] "
                f"Строка {index}/{candidate_count}; row_id={row_id}; "
                f"ошибка: {type(error).__name__}.",
                flush=True,
            )

        try:
            # Этап 4. Сохраняем результат каждой строки отдельной транзакцией:
            # остановка пакета или сбой следующей строки не откатят уже готовые коды.
            with engine.begin() as connection:
                connection.execute(
                    _UPDATE_STATUS,
                    {"url_status": status_value, "row_id": row_id},
                )
        except Exception as error:
            is_http_error = True
            outcome = "FAILURE"
            print(
                f"[VILMED_PRODUCT_DESC_CHECK_LINKS][SAVE][FAILURE] "
                f"Строка {index}/{candidate_count}; row_id={row_id}; "
                f"ошибка: {type(error).__name__}.",
                flush=True,
            )

        if is_http_error:
            error_count += 1
        print(
            f"[VILMED_PRODUCT_DESC_CHECK_LINKS][ROW][{outcome}] "
            f"Строка {index}/{candidate_count}; row_id={row_id}; "
            f"результат: {status_value}.",
            flush=True,
        )
        report(
            total_count=total_count,
            candidate_count=candidate_count,
            processed_count=processed_count,
            error_count=error_count,
            message=(
                f"Обработано {processed_count}/{candidate_count}; "
                f"ошибок: {error_count}."
            ),
        )

        if index < candidate_count and pause_seconds and cancellation.wait(pause_seconds):
            break

    final_status = "stopped" if cancellation.is_set() else "completed"
    print(
        f"[VILMED_PRODUCT_DESC_CHECK_LINKS][FINISH]["
        f"{'STOPPED' if final_status == 'stopped' else 'SUCCESS'}] "
        f"Обработано: {processed_count}/{candidate_count}; ошибок: {error_count}.",
        flush=True,
    )
    return {
        "status": final_status,
        "total_count": total_count,
        "candidate_count": candidate_count,
        "processed_count": processed_count,
        "error_count": error_count,
    }


__all__ = ["run_vilmed_product_desc_check_links"]
