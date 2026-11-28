"""HTTP-адаптер сценария заполнения основного текста категории."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request
from fastapi.responses import FileResponse

from scenarios.almamed import run_almamed_category_text_maker
from scenarios.category_text_maker import CategoryTextMakerStopped
from shared.log_stream import run_with_log_capture
from shared.temp_storage import manage_temp_dir

router = APIRouter()
WORK_TYPE = 'category_text_maker'
JOB_ID = 'category_text_maker_almamed'
_result_id: str | None = None
_result_lock = threading.Lock()


def _run_category_text_job(category_url: str, key_phrase: str, search_engine: str,
                           location_code: int, provider_model: str, temperature: float,
                           max_tokens: int, request_id: str, *, stop_event: threading.Event,
                           progress_callback: Callable[..., None]) -> None:
    provider_id, separator, model = provider_model.partition('|')
    if not separator or not provider_id or not model:
        raise ValueError('Выбери поставщика и модель OpenAI API.')
    try:
        result = run_almamed_category_text_maker(
            category_url, key_phrase, search_engine=search_engine, location_code=location_code,
            provider_id=provider_id, model=model, temperature=temperature, max_tokens=max_tokens,
            stop_event=stop_event, progress_callback=progress_callback,
        )
    except CategoryTextMakerStopped:
        print('[CATEGORY_TEXT_MAKER][JOB][STOPPED] Сценарий завершил текущую операцию; файл результата не создаётся.', flush=True)
        return
    except Exception as error:
        print(f'[CATEGORY_TEXT_MAKER][JOB][FAILURE] Сценарий завершился с ошибкой {type(error).__name__}.', flush=True)
        raise
    if stop_event.is_set():
        print('[CATEGORY_TEXT_MAKER][JOB][STOPPED] Получен сигнал остановки до сохранения результата.', flush=True)
        return
    print('[CATEGORY_TEXT_MAKER][EXPORT][START] Подготовка каталога и запись итогового ответа в TXT.', flush=True)
    temp_dir = manage_temp_dir(request_id, 'create', WORK_TYPE)
    if not temp_dir:
        print('[CATEGORY_TEXT_MAKER][EXPORT][FAILURE] manage_temp_dir не подготовила каталог результата.', flush=True)
        raise RuntimeError('Не удалось подготовить временное хранилище результата.')
    try:
        Path(temp_dir, 'result.txt').write_text(result.answer, encoding='utf-8')
        print(f'[CATEGORY_TEXT_MAKER][EXPORT][SUCCESS] Сохранён TXT: {len(result.answer)} символов.', flush=True)
    except Exception as error:
        print(f'[CATEGORY_TEXT_MAKER][EXPORT][FAILURE] Запись TXT завершилась с ошибкой {type(error).__name__}.', flush=True)
        manage_temp_dir(request_id, 'delete', WORK_TYPE)
        raise


@router.post('/almamed/category-text-maker')
async def submit_category_text_maker(
    request: Request,
    category_url: str = Form(''),
    key_phrase: str = Form(''),
    search_engine: str = Form('yandex'),
    location_code: int = Form(...),
    provider_model: str = Form(''),
    temperature: float = Form(0.7),
    max_tokens: int = Form(4096),
    log_id: str = Form(''),
) -> dict[str, object]:
    global _result_id
    try:
        normalized_log_id = str(uuid.UUID(log_id))
        category_url = str(category_url).strip()
        key_phrase = str(key_phrase).strip()
        if not category_url or not key_phrase:
            raise ValueError('Укажи URL категории и ключевую фразу.')
        provider_id, separator, model = provider_model.partition('|')
        if not separator or not provider_id or not model:
            raise ValueError('Выбери поставщика и модель OpenAI API.')
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(400, str(error) or 'Некорректные входные данные.') from None

    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    request_id = str(uuid.uuid4())
    started = manager.start(
        JOB_ID, run_with_log_capture, normalized_log_id, _run_category_text_job,
        category_url, key_phrase, search_engine, location_code, provider_model,
        temperature, max_tokens, request_id,
    )
    if not started:
        raise HTTPException(409, 'Заполнение основного текста уже выполняется или останавливается.')
    with _result_lock:
        _result_id = request_id
    return {'started': True, 'result_id': request_id, **manager.get_status(JOB_ID)}


@router.post('/almamed/category-text-maker/stop')
async def stop_category_text_maker(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(JOB_ID), **manager.get_status(JOB_ID)}


@router.get('/almamed/category-text-maker/status')
async def category_text_maker_status(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _result_lock:
        request_id = _result_id
    return {**manager.get_status(JOB_ID), 'result_id': request_id}


@router.get('/download/almamed/category-text-maker/{request_id}')
async def download_category_text_maker_result(
    request_id: str, background_tasks: BackgroundTasks,
) -> FileResponse:
    try:
        normalized_id = str(uuid.UUID(request_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=404, detail='Файл не найден.') from None
    temp_dir = manage_temp_dir(normalized_id, 'get', WORK_TYPE)
    if not temp_dir:
        raise HTTPException(status_code=404, detail='Файл не найден или срок его хранения истёк.')
    result_path = Path(temp_dir) / 'result.txt'
    if not result_path.is_file():
        raise HTTPException(status_code=404, detail='Файл не найден или срок его хранения истёк.')
    background_tasks.add_task(manage_temp_dir, normalized_id, 'delete', WORK_TYPE)
    return FileResponse(
        result_path, filename='category_main_text.txt', media_type='text/plain; charset=utf-8',
        background=background_tasks,
    )
