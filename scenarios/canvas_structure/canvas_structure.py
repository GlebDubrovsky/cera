"""Построение структуры сайта (canvas + таблица) по хлебным крошкам скриншотов.

Сценарий универсален для любого сайта: для каждой ссылки из списка делает полный
скриншот, кодирует его в base64 и вместе с промптом отправляет в vision-модель.
Ответ модели содержит HTML-список хлебных крошек, из которых строятся
Obsidian Canvas (JSON) и таблица ``Address / H1 / Breadcrumbs``.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup

from modules.openai_api import (
    OpenAIInputError,
    OpenAIConfigurationError,
    chat_completion_with_retries,
)
from modules.openai_api.retry import OpenAIRequestCancelledError
from modules.site_tools.screenshot import capture_page_screenshot_base64
from shared.prompt_templates import load_prompt_template
from shared.text_extraction import TextExtractionError, extract_between_markers

BREADCRUMBS_PROMPT = 'prompt_get_breadcrumbs.md'
BREADCRUMBS_START = '<ul class="breadcrumbs">'
BREADCRUMBS_END = '</ul>'
MIN_ITERATION_DELAY_SECONDS = 2
DEFAULT_PROVIDER_ID = os.getenv('CANVAS_VISION_PROVIDER', 'claude').strip() or 'claude'
DEFAULT_MODEL = os.getenv('CANVAS_VISION_MODEL', '').strip() or None

# Геометрия узлов Obsidian Canvas — совпадает с наработками generate_canvas.py.
_CANVAS_WIDTH = 500
_CANVAS_HEIGHT = 60
_CANVAS_Y_START = -380
_CANVAS_Y_STEP = 80
_CANVAS_X_BASE = -200
_CANVAS_X_STEP = 250


class CanvasStructureStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


@dataclass(frozen=True)
class PageBreadcrumbs:
    """Хлебные крошки одной страницы, H1 и валидированный ответ модели."""

    address: str
    breadcrumbs: tuple[str, ...]
    h1: str
    raw_answer: str = ''


@dataclass(frozen=True)
class CanvasStructureResult:
    """Готовые данные для сохранения canvas-файла, XLSX-таблицы и TXT-отчёта."""

    pages: tuple[PageBreadcrumbs, ...]
    canvas: dict[str, Any]
    rows: list[list[str]]
    text: str


def _check_stop(stop_event: threading.Event | None, stage: str) -> None:
    if stop_event is not None and stop_event.is_set():
        print(f'[CANVAS_STRUCTURE][{stage}][STOPPED] Получен запрос остановки.', flush=True)
        raise CanvasStructureStopped('Построение структуры canvas остановлено.')


def _sleep_between_iterations(stop_event: threading.Event | None, stage: str) -> None:
    """Выдерживает паузу между страницами и прерывает её по сигналу остановки."""
    if stop_event is not None:
        if stop_event.wait(MIN_ITERATION_DELAY_SECONDS):
            _check_stop(stop_event, stage)
    else:
        time.sleep(MIN_ITERATION_DELAY_SECONDS)


def _extract_breadcrumbs(answer: str) -> str:
    """Валидатор ответа модели: обрезает всё до и после HTML-списка крошек."""
    print(
        f'[CANVAS_STRUCTURE][BREADCRUMBS_VALIDATE][START] Проверка ответа модели; '
        f'символов: {len(answer)}.',
        flush=True,
    )
    try:
        fragment = extract_between_markers(answer, BREADCRUMBS_START, BREADCRUMBS_END)
    except TextExtractionError as error:
        print(
            '[CANVAS_STRUCTURE][BREADCRUMBS_VALIDATE][FAILURE] Ответ не содержит '
            'требуемый HTML-список хлебных крошек.',
            flush=True,
        )
        raise ValueError(str(error)) from None
    print(
        f'[CANVAS_STRUCTURE][BREADCRUMBS_VALIDATE][SUCCESS] Фрагмент крошек: '
        f'{len(fragment)} символов.',
        flush=True,
    )
    return fragment


def _parse_breadcrumbs(fragment: str) -> tuple[str, ...]:
    """Извлекает пункты крошек из валидированного HTML-списка."""
    document = BeautifulSoup(fragment, 'html.parser')
    items = tuple(
        item.get_text(' ', strip=True)
        for item in document.select('ul.breadcrumbs > li')
    )
    if not items:
        print('[CANVAS_STRUCTURE][BREADCRUMBS][FAILURE] Список хлебных крошек пуст.', flush=True)
        raise ValueError('Модель вернула пустой список хлебных крошек.')
    return items


def _completion(
    prompt_text: str,
    data_url: str,
    *,
    model: str | None,
    temperature: float | None,
    max_tokens: int | None,
    provider_id: str | None,
    stop_event: threading.Event | None,
) -> str:
    print(
        '[CANVAS_STRUCTURE][COMPLETION][START] Вызов vision-модели со скриншотом.',
        flush=True,
    )
    messages = [{
        'role': 'user',
        'content': [
            {'type': 'text', 'text': prompt_text},
            {'type': 'image_url', 'image_url': {'url': data_url}},
        ],
    }]
    try:
        result = chat_completion_with_retries(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            provider_id=provider_id,
            timeout_seconds=300,
            response_validator=_extract_breadcrumbs,
            stop_event=stop_event,
        )
    except OpenAIRequestCancelledError as error:
        raise CanvasStructureStopped('Построение структуры canvas остановлено во время запроса.') from error
    if not isinstance(result, str):
        print(
            f'[CANVAS_STRUCTURE][COMPLETION][FAILURE] Валидатор вернул не строку: '
            f'{type(result).__name__}.',
            flush=True,
        )
        raise TypeError('Валидатор ответа должен возвращать строку.')
    print(
        f'[CANVAS_STRUCTURE][COMPLETION][SUCCESS] Получен фрагмент крошек: '
        f'{len(result)} символов.',
        flush=True,
    )
    return result


def _build_canvas(rows: list[dict[str, str]]) -> dict[str, Any]:
    """Строит Obsidian Canvas-структуру из строк Address/H1/Breadcrumbs."""
    nodes: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        level = row['Breadcrumbs'].count('^') + 1
        x = _CANVAS_X_BASE + (level - 1) * _CANVAS_X_STEP
        y = _CANVAS_Y_START + index * _CANVAS_Y_STEP
        nodes.append({
            'id': uuid.uuid4().hex[:16],
            'x': x,
            'y': y,
            'width': _CANVAS_WIDTH,
            'height': _CANVAS_HEIGHT,
            'type': 'text',
            'text': f"## {row['H1']}",
        })
    return {'nodes': nodes, 'edges': []}


def _build_outputs(pages: tuple[PageBreadcrumbs, ...]) -> tuple[list[list[str]], dict[str, Any]]:
    """Формирует строки таблицы и canvas-структуру из собранных крошек."""
    data: list[dict[str, str]] = []
    for page in pages:
        breadcrumbs = ' ^ '.join(page.breadcrumbs)
        data.append({'Address': page.address, 'H1': page.h1, 'Breadcrumbs': breadcrumbs})
    data.sort(key=lambda row: row['Breadcrumbs'])

    rows: list[list[str]] = [['Address', 'H1', 'Breadcrumbs']]
    rows.extend([row['Address'], row['H1'], row['Breadcrumbs']] for row in data)
    return rows, _build_canvas(data)


def _build_text(pages: tuple[PageBreadcrumbs, ...]) -> str:
    """Формирует текстовый отчёт с результатами ответов модели по каждой странице."""
    lines: list[str] = []
    for index, page in enumerate(pages, start=1):
        lines.append(f'=== Страница {index} ===')
        lines.append(f'URL: {page.address}')
        lines.append(f'H1: {page.h1}')
        lines.append('Хлебные крошки: ' + ' > '.join(page.breadcrumbs))
        lines.append('Ответ модели:')
        lines.append(page.raw_answer)
        lines.append('')
    return '\n'.join(lines).strip() + '\n'


def run_canvas_structure(
    urls: list[str],
    *,
    provider_id: str = DEFAULT_PROVIDER_ID,
    model: str | None = DEFAULT_MODEL,
    temperature: float | None = 0.1,
    max_tokens: int | None = 2000,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> CanvasStructureResult:
    """Строит структуру сайта; доступна для прямого вызова из Python.

    Каждая ссылка обрабатывается отдельно: полный скриншот → base64 → vision-модель
    → валидированный список хлебных крошек. Одна неудачная страница не прерывает
    пакет, но если не удалось обработать ни одной, сценарий завершается ошибкой.
    """
    print('[CANVAS_STRUCTURE][START][SUCCESS] Запуск построения структуры canvas.', flush=True)
    report = progress_callback or (lambda **_: None)
    _check_stop(stop_event, 'START')

    normalized_urls = [url.strip() for url in urls if isinstance(url, str) and url.strip()]
    if not normalized_urls:
        raise ValueError('Укажи хотя бы одну ссылку.')
    prompt_text = load_prompt_template(BREADCRUMBS_PROMPT)

    total_count = len(normalized_urls)
    pages: list[PageBreadcrumbs] = []
    error_count = 0
    report(
        total_count=total_count, candidate_count=total_count,
        processed_count=0, error_count=0,
        message=f'Ссылок для обработки: {total_count}.',
    )

    for index, url in enumerate(normalized_urls, start=1):
        _check_stop(stop_event, 'PAGE')
        print(f'[CANVAS_STRUCTURE][PAGE][START] Страница {index}/{total_count}.', flush=True)
        try:
            data_url = capture_page_screenshot_base64(url)
            fragment = _completion(
                prompt_text, data_url,
                model=model, temperature=temperature, max_tokens=max_tokens,
                provider_id=provider_id, stop_event=stop_event,
            )
            breadcrumbs = _parse_breadcrumbs(fragment)
            pages.append(PageBreadcrumbs(
                address=url, breadcrumbs=breadcrumbs, h1=breadcrumbs[-1],
                raw_answer=fragment,
            ))
            print(
                f'[CANVAS_STRUCTURE][PAGE][SUCCESS] Страница {index}/{total_count}; '
                f'крошек: {len(breadcrumbs)}.',
                flush=True,
            )
        except CanvasStructureStopped:
            raise
        except (OpenAIConfigurationError, OpenAIInputError):
            raise
        except Exception as error:
            error_count += 1
            print(
                f'[CANVAS_STRUCTURE][PAGE][FAILURE] Страница {index}/{total_count}; '
                f'ошибка: {type(error).__name__}.',
                flush=True,
            )
        report(
            total_count=total_count, candidate_count=total_count,
            processed_count=index, error_count=error_count,
            message=f'Обработано {index}/{total_count}; ошибок: {error_count}.',
        )
        if index < total_count:
            _sleep_between_iterations(stop_event, 'PAGE')

    if not pages:
        print(
            '[CANVAS_STRUCTURE][FINISH][FAILURE] Ни одна ссылка не обработана успешно.',
            flush=True,
        )
        raise RuntimeError('Ни одна ссылка не обработана успешно.')

    rows, canvas = _build_outputs(tuple(pages))
    text = _build_text(tuple(pages))
    print(
        f'[CANVAS_STRUCTURE][FINISH][SUCCESS] Построено страниц: {len(pages)}; '
        f'узлов canvas: {len(canvas["nodes"])}.',
        flush=True,
    )
    report(
        total_count=total_count, candidate_count=total_count,
        processed_count=total_count, error_count=error_count,
        message='Структура canvas построена.',
    )
    return CanvasStructureResult(pages=tuple(pages), canvas=canvas, rows=rows, text=text)


__all__ = [
    'CanvasStructureResult',
    'CanvasStructureStopped',
    'PageBreadcrumbs',
    'run_canvas_structure',
]
