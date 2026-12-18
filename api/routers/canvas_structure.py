"""HTTP-адаптер сценария построения структуры сайта (canvas + XLSX)."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse

from modules.openai_api import CompletionOptions, completion_from_parts
from scenarios.canvas_structure import CanvasStructureStopped, run_canvas_structure
from shared.log_stream import run_with_log_capture
from shared.temp_storage import manage_temp_dir

router = APIRouter()
WORK_TYPE = 'canvas_structure'
_JOB_ID = 'canvas_structure'

_result_id: str | None = None
_result_lock = threading.Lock()


def _run_canvas_structure_job(
    urls: list[str],
    request_id: str,
    completion: CompletionOptions | None,
    *,
    stop_event: threading.Event,
    progress_callback,
) -> None:
    try:
        result = run_canvas_structure(
            urls,
            completion=completion,
            stop_event=stop_event,
            progress_callback=progress_callback,
        )
    except CanvasStructureStopped:
        print('[CANVAS_STRUCTURE][JOB][STOPPED] Сценарий завершил текущую операцию; файлы результата не создаются.', flush=True)
        return
    except Exception as error:
        print(f'[CANVAS_STRUCTURE][JOB][FAILURE] Сценарий завершился с ошибкой {type(error).__name__}.', flush=True)
        raise
    if stop_event.is_set():
        print('[CANVAS_STRUCTURE][JOB][STOPPED] Получен сигнал остановки до сохранения результата.', flush=True)
        return

    print('[CANVAS_STRUCTURE][EXPORT][START] Подготовка каталога и запись canvas/XLSX.', flush=True)
    temp_dir = manage_temp_dir(request_id, 'create', WORK_TYPE)
    if not temp_dir:
        print('[CANVAS_STRUCTURE][EXPORT][FAILURE] manage_temp_dir не подготовила каталог результата.', flush=True)
        raise RuntimeError('Не удалось подготовить временное хранилище результата.')
    try:
        canvas_path = Path(temp_dir, 'site_structure.canvas')
        canvas_path.write_text(
            json.dumps(result.canvas, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        workbook = pd.DataFrame(result.rows[1:], columns=result.rows[0])
        workbook.to_excel(Path(temp_dir, 'site_structure.xlsx'), index=False)
        Path(temp_dir, 'site_structure.txt').write_text(result.text, encoding='utf-8')
        print(
            f'[CANVAS_STRUCTURE][EXPORT][SUCCESS] Сохранены canvas, XLSX и TXT: '
            f'{len(result.pages)} страниц.',
            flush=True,
        )
    except Exception as error:
        print(f'[CANVAS_STRUCTURE][EXPORT][FAILURE] Запись результата завершилась с ошибкой {type(error).__name__}.', flush=True)
        manage_temp_dir(request_id, 'delete', WORK_TYPE)
        raise


@router.post('/api/canvas-structure/start')
async def submit_canvas_structure(
    request: Request,
    urls_text: str = Form(''),
    log_id: str = Form(''),
    provider_model: str = Form(''),
    temperature: float = Form(0.1),
    max_tokens: int = Form(2000),
    max_attempts: int = Form(3),
    timeout_seconds: float = Form(300),
) -> dict[str, object]:
    urls = [line.strip() for line in urls_text.splitlines() if line.strip()]
    if not urls:
        raise HTTPException(400, 'Укажи хотя бы одну ссылку.')
    try:
        normalized_log_id = str(uuid.UUID(log_id))
        completion = completion_from_parts(
            'canvas_structure',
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
    request_id = str(uuid.uuid4())
    started = manager.start(
        _JOB_ID,
        run_with_log_capture,
        normalized_log_id,
        _run_canvas_structure_job,
        urls,
        request_id,
        completion,
    )
    if not started:
        raise HTTPException(409, 'Построение структуры canvas уже выполняется или останавливается.')
    global _result_id
    with _result_lock:
        _result_id = request_id
    return {'started': True, 'result_id': request_id, **manager.get_status(_JOB_ID)}


@router.post('/api/canvas-structure/stop')
async def stop_canvas_structure(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(_JOB_ID), **manager.get_status(_JOB_ID)}


@router.get('/api/canvas-structure/status')
async def canvas_structure_status(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _result_lock:
        result_id = _result_id
    return {**manager.get_status(_JOB_ID), 'result_id': result_id}


def _normalize_request_id(request_id: str) -> str:
    try:
        return str(uuid.UUID(request_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(404, 'Файл не найден.') from None


@router.get('/download/canvas-structure/{request_id}/canvas')
async def download_canvas_structure_canvas(request_id: str) -> FileResponse:
    normalized_id = _normalize_request_id(request_id)
    temp_dir = manage_temp_dir(normalized_id, 'get', WORK_TYPE)
    result_path = Path(temp_dir or '') / 'site_structure.canvas'
    if not temp_dir or not result_path.is_file():
        raise HTTPException(404, 'Файл не найден или срок его хранения истёк.')
    return FileResponse(result_path, filename='site_structure.canvas', media_type='application/json; charset=utf-8')


@router.get('/download/canvas-structure/{request_id}/xlsx')
async def download_canvas_structure_xlsx(request_id: str) -> FileResponse:
    normalized_id = _normalize_request_id(request_id)
    temp_dir = manage_temp_dir(normalized_id, 'get', WORK_TYPE)
    result_path = Path(temp_dir or '') / 'site_structure.xlsx'
    if not temp_dir or not result_path.is_file():
        raise HTTPException(404, 'Файл не найден или срок его хранения истёк.')
    return FileResponse(
        result_path,
        filename='site_structure.xlsx',
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@router.get('/download/canvas-structure/{request_id}/txt')
async def download_canvas_structure_txt(request_id: str) -> FileResponse:
    normalized_id = _normalize_request_id(request_id)
    temp_dir = manage_temp_dir(normalized_id, 'get', WORK_TYPE)
    result_path = Path(temp_dir or '') / 'site_structure.txt'
    if not temp_dir or not result_path.is_file():
        raise HTTPException(404, 'Файл не найден или срок его хранения истёк.')
    return FileResponse(result_path, filename='site_structure.txt', media_type='text/plain; charset=utf-8')
