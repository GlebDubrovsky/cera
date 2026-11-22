"""Генерация HTML-описаний товаров Vilmed через OpenAI-совместимый API.

Сценарий проверяет товары со статусом ``missing`` и выбранными словами,
параллельно запрашивает HTML и сохраняет валидные ответы в ``html_desc``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from typing import Any

from sqlalchemy import Engine, text

from modules.openai_api import chat_completion
from shared.parallel_tasks import iter_parallel_tasks
from shared.prompt_templates import load_prompt_template, render_prompt_template

TABLE_NAME = "vilmed_description_products"
PROMPT_TEMPLATE_NAME = "prompt_for_product_vilmed_13k.md"
MAX_ATTEMPTS_PER_PRODUCT = 3
MAX_CONSECUTIVE_ERRORS = 6
MAX_WORKERS = 5
ITERATION_DELAY_SECONDS = 1.0
OPENAI_REQUEST_TIMEOUT_SECONDS = 120
_COUNT_TOTAL = text(f"SELECT COUNT(*) FROM {TABLE_NAME}")
_SELECT_CANDIDATES = text(
    f"SELECT row_id, url, product_name, package, specifications, select_imp_words "
    f"FROM {TABLE_NAME} WHERE COALESCE(TRIM(select_imp_words), '') <> '' "
    "AND desc_status = 'missing' "
    "AND COALESCE(TRIM(html_desc), '') = '' ORDER BY row_id"
)


def _parse_words(value: Any) -> list[str]:
    """Проверяет сохранённый JSON-массив выбранных слов."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    words = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return words if len(words) == len(value) else []


def _render_product_prompt(template: str, row: Mapping[str, Any], words: list[str]) -> str:
    """Подставляет обязательные данные и убирает заголовки отсутствующих полей."""
    package = row["package"] if isinstance(row["package"], str) else ""
    specifications = row["specifications"] if isinstance(row["specifications"], str) else ""
    rendered_template = template.replace(
        "{{Комплектация товара:}}", "Комплектация товара:" if package.strip() else ""
    ).replace(
        "{{Характеристики товара:}}",
        "Характеристики товара:" if specifications.strip() else "",
    )
    return render_prompt_template(rendered_template, {
        "link": row["url"].strip(),
        "name": row["product_name"].strip(),
        "configuration": package,
        "characteristic": specifications,
        "words_list": ", ".join(words),
    })


def _clean_html_answer(answer: Any) -> str:
    """Принимает только полный ответ с точной обёрткой описания товара."""
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Ответ модели пуст.")
    cleaned = answer.strip()
    if not cleaned.startswith('<article class="vmd-desc">'):
        raise ValueError("Ответ должен начинаться с <article class=\"vmd-desc\">.")
    if not cleaned.endswith("</article>"):
        raise ValueError("Ответ должен заканчиваться </article>.")
    return cleaned


def _generate_candidate(
    index: int,
    candidate_count: int,
    row: Mapping[str, Any],
    template: str,
    cancellation: threading.Event,
    completion_runner: Callable[..., Mapping[str, Any]],
) -> tuple[str | None, str | None, bool]:
    """Запрашивает и валидирует HTML в worker; БД и счётчики здесь не меняются."""
    row_id = row["row_id"]
    if cancellation.is_set():
        return None, None, True
    print(
        f"[VILMED_PRODUCT_DESC_GET_HTML][PRODUCT][START] "
        f"Товар {index}/{candidate_count}; row_id={row_id}.", flush=True,
    )
    try:
        if not isinstance(row["url"], str) or not row["url"].strip():
            raise ValueError("Не задан URL товара.")
        if not isinstance(row["product_name"], str) or not row["product_name"].strip():
            raise ValueError("Не задано название товара.")
        words = _parse_words(row["select_imp_words"])
        if not words:
            raise ValueError("Список выбранных слов некорректен.")
        prompt = _render_product_prompt(template, row, words)
    except Exception as error:
        return None, type(error).__name__, False

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS_PER_PRODUCT + 1):
        if cancellation.is_set():
            return None, None, True
        try:
            response = completion_runner(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=15000,
                reasoning_enabled=False,
                timeout_seconds=OPENAI_REQUEST_TIMEOUT_SECONDS,
            )
            choices = response.get("choices")
            content = choices[0].get("message", {}).get("content") if choices else None
            html_desc = _clean_html_answer(content)
            print(
                f"[VILMED_PRODUCT_DESC_GET_HTML][ATTEMPT][SUCCESS] "
                f"row_id={row_id}; попытка {attempt}/{MAX_ATTEMPTS_PER_PRODUCT}.", flush=True,
            )
            return html_desc, None, False
        except Exception as error:
            last_error = error
            print(
                f"[VILMED_PRODUCT_DESC_GET_HTML][ATTEMPT][FAILURE] "
                f"row_id={row_id}; попытка {attempt}/{MAX_ATTEMPTS_PER_PRODUCT}; "
                f"ошибка: {type(error).__name__}.", flush=True,
            )
    return None, type(last_error).__name__ if last_error else "ValueError", False


def run_vilmed_product_desc_get_html(
    engine: Engine,
    worker_count: int = 1,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
    completion_runner: Callable[..., Mapping[str, Any]] = chat_completion,
    delay_seconds: float = ITERATION_DELAY_SECONDS,
) -> dict[str, int | str]:
    """Генерирует HTML подходящим товарам в 1–5 потоков.

    Каждый ответ должен точно начинаться с ``<article class="vmd-desc">`` и
    заканчиваться ``</article>``. Для товара выполняются до трёх запросов; свободный
    worker получает следующую задачу с собственной паузой, а после шести ошибок
    подряд по порядку завершения больше не выдаются новые задачи.
    """
    if not 1 <= worker_count <= MAX_WORKERS:
        raise ValueError(f"Количество потоков должно быть от 1 до {MAX_WORKERS}.")
    cancellation = stop_event or threading.Event()
    report = progress_callback or (lambda **_: None)
    with engine.connect() as connection:
        total_count = int(connection.execute(_COUNT_TOTAL).scalar_one())
        candidates = connection.execute(_SELECT_CANDIDATES).mappings().all()

    candidate_count = len(candidates)
    processed_count = error_count = consecutive_errors = 0
    report(
        total_count=total_count, candidate_count=candidate_count,
        processed_count=0, error_count=0,
        message=f"Подходящих товаров: {candidate_count} из {total_count}; потоков: {worker_count}.",
    )
    print(
        f"[VILMED_PRODUCT_DESC_GET_HTML][START][INFO] Подходящих товаров: "
        f"{candidate_count} из {total_count}; потоков: {worker_count}.", flush=True,
    )
    template = load_prompt_template(PROMPT_TEMPLATE_NAME)

    def process_candidate(item: tuple[int, Mapping[str, Any]]) -> tuple[str | None, str | None, bool]:
        index, row = item
        return _generate_candidate(
            index, candidate_count, row, template, cancellation, completion_runner,
        )

    for task_result in iter_parallel_tasks(
        enumerate(candidates, start=1), worker_count, process_candidate,
        stop_event=cancellation, worker_delay_seconds=delay_seconds,
        thread_name_prefix="vilmed-get-html",
    ):
        index, row = task_result.item
        if task_result.error is not None:
            html_desc, failure, interrupted = None, type(task_result.error).__name__, False
        elif task_result.value is None:
            html_desc, failure, interrupted = None, "RuntimeError", False
        else:
            html_desc, failure, interrupted = task_result.value
        if not interrupted:
            row_id = row["row_id"]
            processed_count += 1
            if failure is None:
                try:
                    if html_desc is None:
                        raise RuntimeError("Worker не вернул HTML для сохранения.")
                    with engine.begin() as connection:
                        connection.execute(
                            text(f"UPDATE {TABLE_NAME} SET html_desc = :html_desc WHERE row_id = :row_id"),
                            {"html_desc": html_desc, "row_id": row_id},
                        )
                        saved_html_desc = connection.execute(
                            text(f"SELECT html_desc FROM {TABLE_NAME} WHERE row_id = :row_id"),
                            {"row_id": row_id},
                        ).scalar_one_or_none()
                        if saved_html_desc != html_desc:
                            raise RuntimeError("Записанный HTML не совпал с результатом генерации.")
                except Exception as error:
                    failure = type(error).__name__
            if failure is None:
                consecutive_errors = 0
                outcome = "SUCCESS"
            else:
                error_count += 1
                consecutive_errors += 1
                outcome = "FAILURE"
                print(
                    f"[VILMED_PRODUCT_DESC_GET_HTML][PRODUCT][FAILURE] "
                    f"Товар {index}/{candidate_count}; row_id={row_id}; "
                    f"ошибка: {failure}; подряд: {consecutive_errors}.", flush=True,
                )
            if outcome == "SUCCESS":
                print(
                    f"[VILMED_PRODUCT_DESC_GET_HTML][PRODUCT][SUCCESS] "
                    f"Товар {index}/{candidate_count}; row_id={row_id}.", flush=True,
                )
            report(
                total_count=total_count, candidate_count=candidate_count,
                processed_count=processed_count, error_count=error_count,
                message=f"Обработано {processed_count}/{candidate_count}; ошибок: {error_count}; потоков: {worker_count}.",
            )
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                cancellation.set()


    final_status = "stopped" if cancellation.is_set() else "completed"
    print(
        f"[VILMED_PRODUCT_DESC_GET_HTML][FINISH]["
        f"{'STOPPED' if final_status == 'stopped' else 'SUCCESS'}] "
        f"Обработано: {processed_count}; ошибок: {error_count}; всего подходящих: {candidate_count}.",
        flush=True,
    )
    return {
        "status": final_status, "total_count": total_count,
        "candidate_count": candidate_count, "processed_count": processed_count,
        "error_count": error_count,
    }


__all__ = ["run_vilmed_product_desc_get_html"]
