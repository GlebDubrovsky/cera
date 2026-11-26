"""HTTP-адаптер OpenAI-совместимого chat completion-клиента."""

from __future__ import annotations

import asyncio
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from shared.log_stream import run_with_log_capture
from modules.openai_api import (
    OpenAIAPIError,
    OpenAIConfigurationError,
    OpenAIInputError,
    chat_completion,
    list_models,
    list_providers,
)

router = APIRouter()


class ChatMessage(BaseModel):
    """Текстовое сообщение диалога в формате Chat Completions."""

    model_config = ConfigDict(extra='forbid')

    role: Literal['system', 'user', 'assistant', 'tool']
    content: str = Field(min_length=1, max_length=100_000)


class ChatCompletionRequest(BaseModel):
    """Ограниченная HTTP-модель запроса, совпадающая с контрактом модуля."""

    model_config = ConfigDict(extra='forbid')

    messages: list[ChatMessage] = Field(min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=65_536)
    top_p: float | None = Field(default=None, ge=0, le=1)
    reasoning_enabled: bool | None = None
    provider_id: str | None = Field(default=None, min_length=1, max_length=40, pattern=r'^[a-zA-Z0-9_-]+$')
    log_id: UUID | None = None


@router.get('/api/openai/providers')
async def get_openai_providers() -> list[dict[str, str]]:
    """Возвращает UI только публичные настройки провайдеров из окружения."""
    try:
        return list_providers()
    except OpenAIConfigurationError:
        raise HTTPException(status_code=503, detail='OpenAI API не настроен на сервере.') from None


@router.get('/api/openai/providers/{provider_id}/models')
async def get_openai_models(provider_id: str) -> list[dict[str, str]]:
    """Загружает доступные модели выбранного провайдера без передачи ключа в браузер."""
    try:
        return await asyncio.to_thread(list_models, provider_id)
    except OpenAIConfigurationError:
        raise HTTPException(status_code=400, detail='Провайдер не настроен.') from None
    except OpenAIAPIError:
        raise HTTPException(status_code=502, detail='Не удалось получить модели провайдера.') from None


@router.post('/api/openai/chat/completions')
async def create_chat_completion(request: ChatCompletionRequest) -> dict[str, Any]:
    """Выполняет вызов вне event loop и отправляет принты модуля в SSE-сессию."""
    try:
        return await asyncio.to_thread(
            run_with_log_capture,
            str(request.log_id) if request.log_id else '',
            chat_completion,
            [message.model_dump() for message in request.messages],
            model=request.model,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            top_p=request.top_p,
            reasoning_enabled=request.reasoning_enabled,
            provider_id=request.provider_id,
        )
    except OpenAIInputError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except OpenAIConfigurationError:
        raise HTTPException(status_code=503, detail='OpenAI API не настроен на сервере.') from None
    except OpenAIAPIError:
        raise HTTPException(status_code=502, detail='Не удалось получить ответ от OpenAI API.') from None
