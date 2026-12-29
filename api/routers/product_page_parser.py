"""HTTP-адаптер сценария «Получение данных со страницы» для сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, Form, HTTPException, Request

from scenarios.gnkmed import run_gnkmed_product_page_parser
from scenarios.lorshop import run_lorshop_product_page_parser
from scenarios.product_page_parser import ProductPageParserStopped
from scenarios.riester import run_riester_product_page_parser
from shared.log_stream import run_with_log_capture

router = APIRouter()

SITE_RUNNERS = {
    'lorshop': run_lorshop_product_page_parser,
    'gnkmed': run_gnkmed_product_page_parser,
    'riester': run_riester_product_page_parser,
}

_summaries: dict[str, dict[str, int | str]] = {}
_summaries_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'product_page_parser_{site}'


def _run_product_page_parser_job(
    runner: Callable[..., object],
    site: str,
    *,
    stop_event: threading.Event,
    progress_callback: Callable[..., None],
) -> None:
    try:
        result = runner(stop_event=stop_event, progress_callback=progress_callback)
    except ProductPageParserStopped:
        print('[PRODUCT_PAGE_PARSER][JOB][STOPPED] Обработка остановлена по запросу.', flush=True)
        return
    except Exception as error:
        print(
            f'[PRODUCT_PAGE_PARSER][JOB][FAILURE] Обработка завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    with _summaries_lock:
        _summaries[site] = asdict(result)
    print('[PRODUCT_PAGE_PARSER][JOB][SUCCESS] Сводка обработки сохранена.', flush=True)


@router.post('/{site}/product-page-parser')
async def submit_product_page_parser(
    site: str,
    request: Request,
    log_id: str = Form(''),
) -> dict[str, object]:
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для получения данных со страниц.')
    try:
        normalized_log_id = str(uuid.UUID(log_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, 'Некорректные входные данные.') from None

    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    started = manager.start(
        _job_id(site),
        run_with_log_capture,
        normalized_log_id,
        _run_product_page_parser_job,
        runner,
        site,
    )
    if not started:
        raise HTTPException(409, 'Сбор данных со страниц уже выполняется или останавливается.')
    with _summaries_lock:
        _summaries.pop(site, None)
    return {'started': True, **manager.get_status(_job_id(site))}


@router.post('/{site}/product-page-parser/stop')
async def stop_product_page_parser(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для получения данных со страниц.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {
        'stop_requested': manager.stop(_job_id(site)),
        **manager.get_status(_job_id(site)),
    }


@router.get('/{site}/product-page-parser/status')
async def product_page_parser_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для получения данных со страниц.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _summaries_lock:
        summary = _summaries.get(site)
    return {**manager.get_status(_job_id(site)), 'summary': summary}
