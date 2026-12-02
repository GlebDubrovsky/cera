"""HTTP-адаптер сценария заполнения товарных анонсов для поддерживаемых сайтов."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request
from fastapi.responses import FileResponse

from scenarios.almamed import run_almamed_product_anons_maker
from scenarios.lorshop import run_lorshop_product_anons_maker
from scenarios.gnkmed import run_gnkmed_product_anons_maker
from scenarios.riester import run_riester_product_anons_maker
from scenarios.product_anons_maker import ProductAnonsMakerStopped
from shared.log_stream import run_with_log_capture
from shared.temp_storage import manage_temp_dir

router = APIRouter()
WORK_TYPE = 'product_anons_maker'

SITE_RUNNERS = {
    'almamed': run_almamed_product_anons_maker,
    'lorshop': run_lorshop_product_anons_maker,
    'gnkmed': run_gnkmed_product_anons_maker,
    'riester': run_riester_product_anons_maker,
}

_result_ids: dict[str, str | None] = {}
_result_lock = threading.Lock()


def _job_id(site: str) -> str:
    return f'product_anons_maker_{site}'


def _run_product_anons_job(runner: Callable[..., object], category_url: str, key_phrase: str,
                           search_engine: str, location_code: int, provider_model: str,
                           temperature: float, max_tokens: int, request_id: str, *,
                           stop_event: threading.Event,
                           progress_callback: Callable[..., None]) -> None:
    provider_id, separator, model = provider_model.partition('|')
    if not separator or not provider_id or not model:
        raise ValueError('Выбери поставщика и модель OpenAI API.')
    try:
        result = runner(
            category_url, key_phrase, search_engine=search_engine, location_code=location_code,
            provider_id=provider_id, model=model, temperature=temperature, max_tokens=max_tokens,
            stop_event=stop_event, progress_callback=progress_callback,
        )
    except ProductAnonsMakerStopped:
        print('[PRODUCT_ANONS_MAKER][JOB][STOPPED] Сценарий завершил текущую операцию; файл результата не создаётся.', flush=True)
        return
    except Exception as error:
        print(f'[PRODUCT_ANONS_MAKER][JOB][FAILURE] Сценарий завершился с ошибкой {type(error).__name__}.', flush=True)
        raise
    if stop_event.is_set():
        print('[PRODUCT_ANONS_MAKER][JOB][STOPPED] Получен сигнал остановки до сохранения результата.', flush=True)
        return
    print('[PRODUCT_ANONS_MAKER][EXPORT][START] Подготовка каталога и запись итогового ответа в TXT.', flush=True)
    temp_dir = manage_temp_dir(request_id, 'create', WORK_TYPE)
    if not temp_dir:
        print('[PRODUCT_ANONS_MAKER][EXPORT][FAILURE] manage_temp_dir не подготовила каталог результата.', flush=True)
        raise RuntimeError('Не удалось подготовить временное хранилище результата.')
    try:
        Path(temp_dir, 'result.txt').write_text(result.answer, encoding='utf-8')
        print(f'[PRODUCT_ANONS_MAKER][EXPORT][SUCCESS] Сохранён TXT: {len(result.answer)} символов.', flush=True)
    except Exception as error:
        print(f'[PRODUCT_ANONS_MAKER][EXPORT][FAILURE] Запись TXT завершилась с ошибкой {type(error).__name__}.', flush=True)
        manage_temp_dir(request_id, 'delete', WORK_TYPE)
        raise


@router.post('/{site}/product-anons-maker')
async def submit_product_anons_maker(
    site: str,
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
    runner = SITE_RUNNERS.get(site)
    if runner is None:
        raise HTTPException(404, 'Неизвестный сайт для сценария заполнения анонсов.')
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
        _job_id(site), run_with_log_capture, normalized_log_id, _run_product_anons_job,
        runner, category_url, key_phrase, search_engine, location_code, provider_model,
        temperature, max_tokens, request_id,
    )
    if not started:
        raise HTTPException(409, 'Заполнение анонсов уже выполняется или останавливается.')
    with _result_lock:
        _result_ids[site] = request_id
    return {'started': True, 'result_id': request_id, **manager.get_status(_job_id(site))}


@router.post('/{site}/product-anons-maker/stop')
async def stop_product_anons_maker(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для сценария заполнения анонсов.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(_job_id(site)), **manager.get_status(_job_id(site))}


@router.get('/{site}/product-anons-maker/status')
async def product_anons_maker_status(site: str, request: Request) -> dict[str, object]:
    if site not in SITE_RUNNERS:
        raise HTTPException(404, 'Неизвестный сайт для сценария заполнения анонсов.')
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _result_lock:
        request_id = _result_ids.get(site)
    return {**manager.get_status(_job_id(site)), 'result_id': request_id}


@router.get('/download/{site}/product-anons-maker/{request_id}')
async def download_product_anons_maker_result(
    site: str, request_id: str, background_tasks: BackgroundTasks,
) -> FileResponse:
    if site not in SITE_RUNNERS:
        raise HTTPException(status_code=404, detail='Файл не найден.')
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
        result_path, filename='product_anonses.txt', media_type='text/plain; charset=utf-8',
        background=background_tasks,
    )
