"""HTTP-адаптер сценария «Отбор важных слов» для сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, Form, HTTPException, Request

from modules.openai_api import CompletionOptions, completion_from_parts
from scenarios.gnkmed import run_gnkmed_product_words_selection
from scenarios.lorshop import run_lorshop_product_words_selection
from scenarios.product_words_selection import ProductWordsSelectionStopped
from scenarios.riester import run_riester_product_words_selection
from shared.log_stream import run_with_log_capture

router = APIRouter()

SITE_RUNNERS = {
    'lorshop': run_lorshop_product_words_selection,
    'gnkmed': run_gnkmed_product_words_selection,
    'riester': run_riester_product_words_selection,
}

_summaries: dict[str, dict[str, int | str]] = {}
_summaries_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'product_words_selection_{site}'


def _run_product_words_selection_job(
    runner: Callable[..., object],
    site: str,
    worker_count: int,
    completion: CompletionOptions | None,
    *,
    stop_event: threading.Event,
    progress_callback: Callable[..., None],
) -> None:
    try:
        result = runner(
            completion=completion,
            worker_count=worker_count,
            stop_event=stop_event,
            progress_callback=progress_callback,
        )
    except ProductWordsSelectionStopped:
        print('[PRODUCT_WORDS_SELECTION][JOB][STOPPED] Обработка остановлена по запросу.', flush=True)
        return
    except Exception as error:
        print(
            f'[PRODUCT_WORDS_SELECTION][JOB][FAILURE] Обработка завершилась с ошибкой '
            f'{type(error).__name__}.', flush=True,
        )
        raise
    with _summaries_lock:
        _summaries[site] = asdict(result)
    print('[PRODUCT_WORDS_SELECTION][JOB][SUCCESS] Сводка обработки сохранена.', flush=True)


@router.post('/{site}/product-words-selection')
async def submit_product_words_selection(
    site: str,
    request: Request,
    log_id: str = Form(''),
    worker_count: int = Form(5),
    provider_model: str = Form(''),
    temperature: float = Form(0.1),
    max_tokens: int = Form(32000),
    max_attempts: int = Form(3),
    timeout_seconds: float = Form(300),
) -> dict[str, object]:
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для отбора важных слов.')
    if not 1 <= worker_count <= 5:
        raise HTTPException(400, 'Количество потоков должно быть от 1 до 5.')
    try:
        normalized_log_id = str(uuid.UUID(log_id))
        completion = completion_from_parts(
            'product_words_selection',
            provider_model=provider_model or None,
            temperature=temperature,
            max_tokens=max_tokens,
            max_attempts=max_attempts,
            timeout_seconds=timeout_seconds,
        )
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(400, str(error) or 'Некорректные входные данные.') from None

    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    started = manager.start(
        _job_id(site),
        run_with_log_capture,
        normalized_log_id,
        _run_product_words_selection_job,
        runner,
        site,
        worker_count,
        completion,
    )
    if not started:
        raise HTTPException(409, 'Отбор важных слов уже выполняется или останавливается.')
    with _summaries_lock:
        _summaries.pop(site, None)
    return {'started': True, **manager.get_status(_job_id(site))}


@router.post('/{site}/product-words-selection/stop')
async def stop_product_words_selection(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для отбора важных слов.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {
        'stop_requested': manager.stop(_job_id(site)),
        **manager.get_status(_job_id(site)),
    }


@router.get('/{site}/product-words-selection/status')
async def product_words_selection_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для отбора важных слов.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _summaries_lock:
        summary = _summaries.get(site)
    return {**manager.get_status(_job_id(site)), 'summary': summary}
