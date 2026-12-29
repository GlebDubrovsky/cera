"""HTTP-адаптер сценария «Поиск SERP» для сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, Form, HTTPException, Request

from scenarios.gnkmed import run_gnkmed_product_serp
from scenarios.lorshop import run_lorshop_product_serp
from scenarios.riester import run_riester_product_serp
from shared.log_stream import run_with_log_capture

router = APIRouter()

SITE_RUNNERS = {
    'lorshop': run_lorshop_product_serp,
    'gnkmed': run_gnkmed_product_serp,
    'riester': run_riester_product_serp,
}

_summaries: dict[str, dict[str, int | str]] = {}
_summaries_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'product_serp_{site}'


def _run_product_serp_job(
    runner: Callable[..., object],
    site: str,
    worker_count: int,
    *,
    stop_event: threading.Event,
    progress_callback: Callable[..., None],
) -> None:
    try:
        result = runner(
            worker_count=worker_count,
            stop_event=stop_event,
            progress_callback=progress_callback,
        )
    except Exception as error:
        print(
            f'[PRODUCT_SERP][JOB][FAILURE] Обработка завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    with _summaries_lock:
        _summaries[site] = asdict(result)
    print('[PRODUCT_SERP][JOB][SUCCESS] Сводка обработки сохранена.', flush=True)


@router.post('/{site}/product-serp')
async def submit_product_serp(
    site: str,
    request: Request,
    log_id: str = Form(''),
    worker_count: int = Form(5),
) -> dict[str, object]:
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для сбора SERP.')
    if not 1 <= worker_count <= 10:
        raise HTTPException(400, 'Количество потоков должно быть от 1 до 10.')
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
        _run_product_serp_job,
        runner,
        site,
        worker_count,
    )
    if not started:
        raise HTTPException(409, 'Сбор SERP уже выполняется или останавливается.')
    with _summaries_lock:
        _summaries.pop(site, None)
    return {'started': True, **manager.get_status(_job_id(site))}


@router.post('/{site}/product-serp/stop')
async def stop_product_serp(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для сбора SERP.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {
        'stop_requested': manager.stop(_job_id(site)),
        **manager.get_status(_job_id(site)),
    }


@router.get('/{site}/product-serp/status')
async def product_serp_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для сбора SERP.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _summaries_lock:
        summary = _summaries.get(site)
    return {**manager.get_status(_job_id(site)), 'summary': summary}
