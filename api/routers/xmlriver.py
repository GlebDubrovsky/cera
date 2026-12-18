"""FastAPI-адаптер модулей XMLRiver: запуск, остановка и статус задач.

Вкладки интерфейса работают через общий контроллер запуска: POST start ставит
задачу в очередь и возвращает JSON со статусом, GET status опрашивает прогресс,
а POST stop запрашивает вежливую остановку между фразами. Результат остаётся
доступным для скачивания по ``/download/xmlriver/{module_id}/{request_id}``.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from pathlib import Path
from typing import Any, Literal, Mapping

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from modules.xmlriver.export import append_frequency_values_xlsx, write_results_xlsx
from modules.xmlriver.locations import is_valid_location
from modules.xmlriver.options import get_module_options, normalize_settings
from modules.xmlriver.registry import MODULES
from modules.xmlriver.service import XMLRiverConfigurationError, run_module
from shared.log_stream import run_with_log_capture
from shared.phrase_import import PhraseInputError, parse_phrases
from shared.temp_storage import manage_temp_dir

router = APIRouter()
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_result_ids: dict[str, str | None] = {}
_result_lock = threading.Lock()


class GoogleSERPRequest(BaseModel):
    """JSON-контракт запуска Google SERP для внутренних клиентов и сценариев."""

    model_config = ConfigDict(extra="forbid")

    phrases: list[str] = Field(min_length=1, max_length=1000)
    top_n: Literal[10, 20, 30] = 10
    settings: dict[str, Any] | None = None
    location_code: int | None = None


def _job_id(module_id: str) -> str:
    return f"xmlriver_{module_id}"


def _run_xmlriver_job(
    module_id: str,
    phrases_text: str,
    filename: str,
    content: bytes,
    top_n: int,
    phrasal_only: bool,
    settings: Mapping[str, Any] | None,
    location_code: int | None,
    request_id: str,
    *,
    stop_event: Any,
    progress_callback: Any,
) -> None:
    """Обрабатывает запрос в фоновом потоке и сохраняет XLSX во временную папку."""
    work_type = f"xmlriver_{module_id}"
    try:
        phrases = parse_phrases(phrases_text, filename or None, content or None)
        print(f"[XMLRIVER][{module_id.upper()}][INPUT][SUCCESS] Подготовлено фраз: {len(phrases)}.", flush=True)

        frequency_mode = "base"
        if module_id == "frequency":
            frequency_mode = "phrasal" if filename and phrasal_only else "both"

        run_arguments: dict[str, Any] = {"top_n": top_n}
        if frequency_mode != "base":
            run_arguments["frequency_mode"] = frequency_mode
        if settings is not None:
            run_arguments["settings"] = settings
        if location_code is not None:
            run_arguments["location_code"] = location_code

        results = run_module(
            module_id,
            phrases,
            progress_callback=progress_callback,
            stop_event=stop_event,
            **run_arguments,
        )
        if stop_event.is_set():
            print(f"[XMLRIVER][{module_id.upper()}][JOB][STOPPED] Получен сигнал остановки; результат не сохраняется.", flush=True)
            return

        print(f"[XMLRIVER][{module_id.upper()}][EXPORT][START] Формирование таблицы XLSX.", flush=True)
        temp_dir = manage_temp_dir(request_id, "create", work_type)
        if not temp_dir:
            raise RuntimeError("Не удалось подготовить временное хранилище результата.")
        output_path = Path(temp_dir) / "result.xlsx"
        if module_id == "frequency" and filename:
            append_frequency_values_xlsx(output_path, content, results, frequency_mode)
        else:
            write_results_xlsx(output_path, module_id, results)
        print(f"[XMLRIVER][{module_id.upper()}][EXPORT][SUCCESS] Файл XLSX готов.", flush=True)
    except Exception:
        manage_temp_dir(request_id, "delete", work_type)
        print(f"[XMLRIVER][{module_id.upper()}][JOB][FAILURE] Задача прервана; временный результат удалён.", flush=True)
        raise


@router.post("/api/xmlriver/{module_id}/start")
async def start_xmlriver(
    module_id: str,
    request: Request,
    phrases_text: str = Form(""),
    phrases_file: UploadFile | None = File(None),
    log_id: str = Form(""),
    top_n: int = Form(10),
    phrasal_only: bool = Form(False),
    settings_mode: Literal["simple", "detailed"] = Form("simple"),
    settings_json: str = Form("{}"),
    location_code: str = Form(""),
) -> dict[str, object]:
    if module_id not in MODULES:
        raise HTTPException(404, "Модуль XMLRiver не найден.")

    filename = phrases_file.filename or "" if phrases_file else ""
    content = await phrases_file.read(MAX_UPLOAD_BYTES + 1) if phrases_file and filename else b""
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "Размер XLSX-файла не должен превышать 10 МБ.")

    try:
        parse_phrases(phrases_text, filename or None, content or None)
    except PhraseInputError as error:
        raise HTTPException(400, str(error)) from None

    detailed_settings: Mapping[str, Any] | None = None
    selected_location: int | None = None
    if settings_mode == "detailed":
        try:
            parsed_settings = json.loads(settings_json)
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(400, "Некорректный формат детальных параметров.") from None
        if not isinstance(parsed_settings, dict):
            raise HTTPException(400, "Детальные параметры должны быть объектом.")
        if location_code:
            try:
                selected_location = int(location_code)
            except ValueError:
                raise HTTPException(400, "Некорректный код локации.") from None
        try:
            normalize_settings(module_id, parsed_settings)
            if selected_location is not None and not is_valid_location(module_id, selected_location):
                raise ValueError("Код локации отсутствует в справочнике России для выбранного модуля.")
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        detailed_settings = parsed_settings

    try:
        normalized_log_id = str(uuid.UUID(log_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(400, "Некорректный идентификатор журнала.") from None

    manager = getattr(request.app.state, "job_manager", None)
    if manager is None:
        raise HTTPException(503, "Менеджер фоновых задач недоступен.")

    request_id = str(uuid.uuid4())
    started = manager.start(
        _job_id(module_id),
        run_with_log_capture,
        normalized_log_id,
        _run_xmlriver_job,
        module_id,
        phrases_text,
        filename,
        content,
        top_n,
        phrasal_only,
        detailed_settings,
        selected_location,
        request_id,
    )
    if not started:
        raise HTTPException(409, "Обработка уже выполняется или останавливается.")
    with _result_lock:
        _result_ids[module_id] = request_id
    return {"started": True, "result_id": request_id, **manager.get_status(_job_id(module_id))}


@router.post("/api/xmlriver/{module_id}/stop")
async def stop_xmlriver(module_id: str, request: Request) -> dict[str, object]:
    if module_id not in MODULES:
        raise HTTPException(404, "Модуль XMLRiver не найден.")
    manager = getattr(request.app.state, "job_manager", None)
    if manager is None:
        raise HTTPException(503, "Менеджер фоновых задач недоступен.")
    return {"stop_requested": manager.stop(_job_id(module_id)), **manager.get_status(_job_id(module_id))}


@router.get("/api/xmlriver/{module_id}/status")
async def status_xmlriver(module_id: str, request: Request) -> dict[str, object]:
    if module_id not in MODULES:
        raise HTTPException(404, "Модуль XMLRiver не найден.")
    manager = getattr(request.app.state, "job_manager", None)
    if manager is None:
        raise HTTPException(503, "Менеджер фоновых задач недоступен.")
    with _result_lock:
        result_id = _result_ids.get(module_id)
    return {**manager.get_status(_job_id(module_id)), "result_id": result_id}


@router.get("/api/xmlriver/options/{module_id}")
async def xmlriver_module_options(module_id: str) -> dict[str, Any]:
    """Возвращает параметры вкладки и только российские локации её сервиса."""
    try:
        return get_module_options(module_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Модуль XMLRiver не найден.") from None


@router.post("/api/xmlriver/google_serp")
async def run_google_serp_api(request: GoogleSERPRequest) -> dict[str, Any]:
    """Возвращает результаты Google SERP в JSON через тот же публичный сервис."""
    run_arguments: dict[str, Any] = {"top_n": request.top_n}
    if request.settings is not None:
        run_arguments["settings"] = request.settings
    if request.location_code is not None:
        run_arguments["location_code"] = request.location_code
    try:
        results = await asyncio.to_thread(
            run_with_log_capture,
            "",
            run_module,
            "google_serp",
            request.phrases,
            **run_arguments,
        )
    except XMLRiverConfigurationError:
        raise HTTPException(status_code=503, detail="XMLRiver не настроен на сервере.") from None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except Exception:
        raise HTTPException(status_code=502, detail="Не удалось получить результаты Google через XMLRiver.") from None
    return {"module": "google_serp", "results": results}


@router.get("/download/xmlriver/{module_id}/{request_id}")
async def download_result(module_id: str, request_id: str, background_tasks: BackgroundTasks) -> FileResponse:
    if module_id not in MODULES:
        raise HTTPException(status_code=404, detail="Файл не найден.")
    try:
        normalized_id = str(uuid.UUID(request_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=404, detail="Файл не найден.") from None

    work_type = f"xmlriver_{module_id}"
    temp_dir = manage_temp_dir(normalized_id, "get", work_type)
    if not temp_dir:
        raise HTTPException(status_code=404, detail="Файл не найден или срок его хранения истёк.")
    result_path = Path(temp_dir) / "result.xlsx"
    if not result_path.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден или срок его хранения истёк.")
    background_tasks.add_task(manage_temp_dir, normalized_id, "delete", work_type)
    return FileResponse(
        result_path,
        filename=f"xmlriver_{module_id}.xlsx",
        media_type=XLSX_MEDIA_TYPE,
        background=background_tasks,
    )
