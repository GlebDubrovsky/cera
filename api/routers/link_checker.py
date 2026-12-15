"""HTTP-адаптер сценария «Проверка ссылок» для поддерживаемых сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, Form, HTTPException, Request

from scenarios.link_checker import LinkCheckerStopped
from scenarios.lorshop import run_lorshop_link_checker
from scenarios.gnkmed import run_gnkmed_link_checker
from scenarios.riester import run_riester_link_checker
from shared.log_stream import run_with_log_capture

router = APIRouter()

SITE_RUNNERS = {
    'lorshop': run_lorshop_link_checker,
    'gnkmed': run_gnkmed_link_checker,
    'riester': run_riester_link_checker,
}

_summaries: dict[str, dict[str, int | str]] = {}
_summaries_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'link_checker_{site}'


def _run_link_checker_job(
    runner: Callable[..., object],
    site: str,
    scope: str,
    worker_count: int,
    *,
    stop_event: threading.Event,
    progress_callback: Callable[..., None],
) -> None:
    try:
        result = runner(
            scope=scope,
            worker_count=worker_count,
            stop_event=stop_event,
            progress_callback=progress_callback,
        )
    except LinkCheckerStopped:
        print('[LINK_CHECKER][JOB][STOPPED] Проверка остановлена по запросу.', flush=True)
        return
    except Exception as error:
        print(
            f'[LINK_CHECKER][JOB][FAILURE] Проверка завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    with _summaries_lock:
        _summaries[site] = asdict(result)
    print('[LINK_CHECKER][JOB][SUCCESS] Сводка проверки сохранена.', flush=True)


@router.post('/{site}/link-checker')
async def submit_link_checker(
    site: str,
    request: Request,
    log_id: str = Form(''),
    scope: str = Form('all'),
    worker_count: str = Form('5'),
) -> dict[str, object]:
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для проверки ссылок.')
    normalized_scope = (scope or 'all').strip().lower()
    if normalized_scope not in {'all', 'categories', 'products'}:
        raise HTTPException(400, 'Некорректный scope проверки ссылок.')
    try:
        normalized_worker_count = int(worker_count)
    except (ValueError, TypeError):
        raise HTTPException(400, 'Некорректное число потоков проверки ссылок.') from None
    if not 1 <= normalized_worker_count <= 10:
        raise HTTPException(400, 'Число потоков должно быть от 1 до 10.')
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
        _run_link_checker_job,
        runner,
        site,
        normalized_scope,
        normalized_worker_count,
    )
    if not started:
        raise HTTPException(409, 'Проверка ссылок уже выполняется или останавливается.')
    with _summaries_lock:
        _summaries.pop(site, None)
    return {'started': True, **manager.get_status(_job_id(site))}


@router.post('/{site}/link-checker/stop')
async def stop_link_checker(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для проверки ссылок.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(_job_id(site)), **manager.get_status(_job_id(site))}


@router.get('/{site}/link-checker/status')
async def link_checker_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для проверки ссылок.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _summaries_lock:
        summary = _summaries.get(site)
    return {**manager.get_status(_job_id(site)), 'summary': summary}
