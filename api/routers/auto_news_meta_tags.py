"""HTTP-адаптер запуска сценария генерации NEWS-метатегов и выдачи ZIP."""

from __future__ import annotations

import threading
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request
from fastapi.responses import FileResponse

from modules.openai_api import CompletionOptions, completion_from_parts
from scenarios.auto_news_meta_tags import run_auto_news_meta_tags
from shared.log_stream import run_with_log_capture
from shared.temp_storage import manage_temp_dir

router = APIRouter()
WORK_TYPE = 'auto_news_meta_tags'
_JOB_ID = 'auto_news_meta_tags'
MAX_FILENAME_LENGTH = 120

_result_id: str | None = None
_result_lock = threading.Lock()


def _safe_filename(title: str, index: int, used_names: set[str]) -> str:
    """Нормализует заголовок в безопасное имя и устраняет совпадения."""
    safe_title = ''.join(char if char.isalnum() or char in ' -_.' else '_' for char in title)
    safe_title = ' '.join(safe_title.split()).strip(' ._')[:MAX_FILENAME_LENGTH].rstrip(' .')
    base_name = safe_title or f'page_{index}'
    candidate = f'{base_name}.txt'
    suffix = 2
    while candidate.casefold() in used_names:
        candidate = f'{base_name} ({suffix}).txt'
        suffix += 1
    used_names.add(candidate.casefold())
    return candidate


def _run_job(
    urls: list[str],
    completion: CompletionOptions | None,
    *,
    stop_event: threading.Event,
    progress_callback,
) -> None:
    """Запускает сценарий и сохраняет успешные ответы как отдельные TXT в ZIP."""
    global _result_id
    results = run_auto_news_meta_tags(
        urls,
        completion=completion,
        stop_event=stop_event,
        progress_callback=progress_callback,
    )
    with _result_lock:
        _result_id = None
    if stop_event.is_set():
        print('[AUTO_NEWS][JOB][STOPPED] Обработка остановлена; архив не создаётся.', flush=True)
        return
    successful_results = [result for result in results if result.answer]
    failed_count = len(results) - len(successful_results)
    if not successful_results:
        print(f'[AUTO_NEWS][JOB][FAILURE] Успешных ответов нет; ошибок: {failed_count}.', flush=True)
        return

    request_id = str(uuid.uuid4())
    temp_dir = manage_temp_dir(request_id, 'create', WORK_TYPE)
    if not temp_dir:
        raise RuntimeError('Не удалось подготовить временное хранилище результата.')
    try:
        output_dir = Path(temp_dir)
        used_names: set[str] = set()
        text_files: list[Path] = []
        for index, result in enumerate(successful_results, start=1):
            file_path = output_dir / _safe_filename(result.title, index, used_names)
            file_path.write_text(result.answer, encoding='utf-8')
            text_files.append(file_path)
        archive_path = output_dir / 'result.zip'
        with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for file_path in text_files:
                archive.write(file_path, arcname=file_path.name)
        print(f'[AUTO_NEWS][EXPORT][SUCCESS] Подготовлено текстовых файлов: {len(text_files)}.', flush=True)
    except Exception:
        manage_temp_dir(request_id, 'delete', WORK_TYPE)
        print('[AUTO_NEWS][EXPORT][FAILURE] Не удалось подготовить архив результатов.', flush=True)
        raise
    with _result_lock:
        _result_id = request_id


@router.post('/auto-landings/meta-tags-news/start')
async def submit_auto_news_meta_tags(
    request: Request,
    links_text: str = Form(''),
    log_id: str = Form(''),
    provider_model: str = Form(''),
    temperature: float = Form(0.7),
    max_tokens: int = Form(4096),
    max_attempts: int = Form(3),
    timeout_seconds: float = Form(300),
) -> dict[str, object]:
    """Принимает URL из формы и запускает сценарий в фоновой задаче."""
    urls = [line.strip() for line in links_text.splitlines() if line.strip()]
    if not urls:
        raise HTTPException(400, 'Укажи хотя бы одну ссылку на новость.')
    try:
        normalized_log_id = str(uuid.UUID(log_id))
        completion = completion_from_parts(
            'auto_news_meta_tags',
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
    global _result_id
    with _result_lock:
        _result_id = None
    started = manager.start(
        _JOB_ID,
        run_with_log_capture,
        normalized_log_id,
        _run_job,
        urls,
        completion,
    )
    if not started:
        raise HTTPException(409, 'Обработка мета-тегов уже выполняется или останавливается.')
    return {'started': True, **manager.get_status(_JOB_ID)}


@router.post('/auto-landings/meta-tags-news/stop')
async def stop_auto_news_meta_tags(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    return {'stop_requested': manager.stop(_JOB_ID), **manager.get_status(_JOB_ID)}


@router.get('/auto-landings/meta-tags-news/status')
async def auto_news_meta_tags_status(request: Request) -> dict[str, object]:
    manager = getattr(request.app.state, 'job_manager', None)
    if manager is None:
        raise HTTPException(503, 'Менеджер фоновых задач недоступен.')
    with _result_lock:
        result_id = _result_id
    return {**manager.get_status(_JOB_ID), 'result_id': result_id}


@router.get('/download/auto-landings/meta-tags-news/{request_id}')
async def download_auto_news_result(request_id: str, background_tasks: BackgroundTasks) -> FileResponse:
    try:
        normalized_id = str(uuid.UUID(request_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=404, detail='Файл не найден.') from None
    temp_dir = manage_temp_dir(normalized_id, 'get', WORK_TYPE)
    if not temp_dir:
        raise HTTPException(status_code=404, detail='Файл не найден или срок его хранения истёк.')
    archive_path = Path(temp_dir) / 'result.zip'
    if not archive_path.is_file():
        raise HTTPException(status_code=404, detail='Файл не найден или срок его хранения истёк.')
    background_tasks.add_task(manage_temp_dir, normalized_id, 'delete', WORK_TYPE)
    return FileResponse(
        archive_path,
        filename='auto_news_meta_tags.zip',
        media_type='application/zip',
        background=background_tasks,
    )
