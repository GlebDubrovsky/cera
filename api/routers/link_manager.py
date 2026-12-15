"""HTTP-адаптер сценария «Менеджер ссылок» для поддерживаемых сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from scenarios.link_manager import LinkManagerStopped
from scenarios.lorshop import run_lorshop_link_manager
from scenarios.gnkmed import run_gnkmed_link_manager
from scenarios.riester import run_riester_link_manager
from shared.log_stream import run_with_log_capture
from shared.phrase_import import PhraseInputError, parse_urls

router = APIRouter()

SITE_RUNNERS = {
    'lorshop': run_lorshop_link_manager,
    'gnkmed': run_gnkmed_link_manager,
    'riester': run_riester_link_manager,
}

_summaries: dict[str, dict[str, int | str]] = {}
_summaries_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'link_manager_{site}'


def _run_link_manager_job(
    runner: Callable[..., object],
    action: str,
    urls: list[str],
    site: str,
    worker_count: int,
    *,
    stop_event: threading.Event,
    progress_callback: Callable[..., None],
) -> None:
    try:
        result = runner(
            urls,
            action,
            worker_count=worker_count,
            stop_event=stop_event,
            progress_callback=progress_callback,
        )
    except LinkManagerStopped:
        print('[LINK_MANAGER][JOB][STOPPED] Обработка остановлена по запросу.', flush=True)
        return
    except Exception as error:
        print(
            f'[LINK_MANAGER][JOB][FAILURE] Обработка завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    with _summaries_lock:
        _summaries[site] = asdict(result)
    print('[LINK_MANAGER][JOB][SUCCESS] Сводка обработки сохранена.', flush=True)


@router.post('/{site}/link-manager')
async def submit_link_manager(
    site: str,
    request: Request,
    action: str = Form(...),
    urls_text: str = Form(''),
    file: UploadFile | None = File(default=None),
    log_id: str = Form(''),
    worker_count: int = Form(5),
) -> dict[str, object]:
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для менеджера ссылок.')
    if not 1 <= worker_count <= 10:
        raise HTTPException(400, 'Количество потоков должно быть от 1 до 10.')
    try:
        normalized_log_id = str(uuid.UUID(log_id))
        urls = parse_urls(
            urls_text,
            uploaded_filename=file.filename if file else None,
            uploaded_content=await file.read() if file else None,
        )
    except PhraseInputError as error:
        raise HTTPException(400, str(error)) from None
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(400, 'Некорректные входные данные.') from None

    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    started = manager.start(
        _job_id(site),
        run_with_log_capture,
        normalized_log_id,
        _run_link_manager_job,
        runner,
        action,
        urls,
        site,
        worker_count,
    )
    if not started:
        raise HTTPException(409, 'Менеджер ссылок уже выполняется или останавливается.')
    with _summaries_lock:
        _summaries.pop(site, None)
    return {'started': True, **manager.get_status(_job_id(site))}


@router.post('/{site}/link-manager/stop')
async def stop_link_manager(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для менеджера ссылок.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(_job_id(site)), **manager.get_status(_job_id(site))}


@router.get('/{site}/link-manager/status')
async def link_manager_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для менеджера ссылок.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _summaries_lock:
        summary = _summaries.get(site)
    return {**manager.get_status(_job_id(site)), 'summary': summary}
