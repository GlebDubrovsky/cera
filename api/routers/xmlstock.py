"""HTTP-адаптер для запросов к инструментам XMLStock."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from modules.xmlstock import (
    XMLStockAPIError,
    XMLStockConfigurationError,
    XMLStockInputError,
    request_xmlstock,
    request_xmlstock_batch,
)
from shared.log_stream import run_with_log_capture
from shared.phrase_import import PhraseInputError, parse_phrases

router = APIRouter()
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class XMLStockRequest(BaseModel):
    """Входной контракт для режима, метода и именованных параметров API."""

    model_config = ConfigDict(extra='forbid')

    params: dict[str, Any] = Field(default_factory=dict, max_length=20)
    output_format: str = Field(default='xml', max_length=10)
    method: str = Field(default='GET', max_length=10)
    log_id: UUID | None = None


@router.post('/api/xmlstock/{tool}')
async def execute_xmlstock_request(tool: str, request: XMLStockRequest) -> dict[str, Any]:
    """Запускает единый публичный клиент вне event loop и безопасно отображает ошибки."""
    try:
        return await asyncio.to_thread(
            run_with_log_capture,
            str(request.log_id) if request.log_id else '',
            request_xmlstock,
            tool,
            request.params,
            output_format=request.output_format,
            method=request.method,
        )
    except XMLStockInputError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except XMLStockConfigurationError:
        raise HTTPException(status_code=503, detail='XMLStock не настроен на сервере.') from None
    except XMLStockAPIError:
        raise HTTPException(status_code=502, detail='Не удалось получить ответ от XMLStock.') from None


@router.post('/api/xmlstock/{tool}/batch')
async def execute_xmlstock_batch_request(
    tool: str,
    phrases_text: str = Form(''),
    phrases_file: UploadFile | None = File(None),
    params_json: str = Form('{}'),
    output_format: str = Form('xml'),
    method: str = Form('GET'),
    log_id: str = Form(''),
) -> dict[str, Any]:
    """Parse one phrase source and run the batch outside the event loop."""
    filename = phrases_file.filename or '' if phrases_file else ''
    content = await phrases_file.read(MAX_UPLOAD_BYTES + 1) if phrases_file and filename else b''
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail='Размер XLSX-файла не должен превышать 10 МБ.')

    try:
        params = json.loads(params_json)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=400, detail='Некорректный формат дополнительных параметров.') from None
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail='Дополнительные параметры должны быть объектом.')
    if 'query' in params:
        raise HTTPException(status_code=400, detail='Поисковый запрос передаётся через список фраз.')
    if tool == 'yandex_wordstat' and params.get('pagetype', 'words') == 'regionsTree':
        raise HTTPException(status_code=400, detail='regionsTree выполняется отдельно и не принимает список фраз.')

    try:
        phrases = await asyncio.to_thread(parse_phrases, phrases_text, filename or None, content or None)
        return await asyncio.to_thread(
            run_with_log_capture,
            log_id,
            request_xmlstock_batch,
            tool,
            phrases,
            params,
            output_format=output_format,
            method=method,
        )
    except PhraseInputError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except XMLStockInputError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except XMLStockConfigurationError:
        raise HTTPException(status_code=503, detail='XMLStock не настроен на сервере.') from None
    except XMLStockAPIError:
        raise HTTPException(status_code=502, detail='Не удалось получить ответ от XMLStock.') from None
