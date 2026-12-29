"""Сценарий подготовки метатегов новостей через общий сборщик и OpenAI API."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from modules.openai_api import (
    CompletionOptions,
    OpenAIAPIError,
    OpenAIConfigurationError,
    OpenAIInputError,
    OpenAIRequestCancelledError,
    get_completion_preset,
)
from shared.page_content import PageFetchError, PageInputError, fetch_page_content
from shared.prompt_templates import PromptTemplateError, load_prompt_template, render_prompt_template

MAX_URLS_PER_RUN = 50
PROMPT_TEMPLATE_NAME = 'prompt_auto_news_meta_tags.md'


class AutoNewsInputError(ValueError):
    """Список URL не соответствует контракту сценария."""


@dataclass(frozen=True)
class AutoNewsMetaTagsResult:
    """Результат обработки одного URL: ответ модели или краткая ошибка."""

    url: str
    title: str
    answer: str
    error: str


def _normalize_urls(urls: Sequence[str]) -> list[str]:
    if isinstance(urls, (str, bytes)) or not isinstance(urls, Sequence):
        raise AutoNewsInputError('Передай список URL, по одному на строку.')
    normalized = [url.strip() for url in urls if isinstance(url, str) and url.strip()]
    if len(normalized) != len(urls):
        raise AutoNewsInputError('Каждая заполненная строка должна содержать URL.')
    if not normalized or len(normalized) > MAX_URLS_PER_RUN:
        raise AutoNewsInputError(f'Укажи от 1 до {MAX_URLS_PER_RUN} URL.')
    return normalized


def run_auto_news_meta_tags(
    urls: Sequence[str],
    completion: CompletionOptions | None = None,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
) -> list[AutoNewsMetaTagsResult]:
    """Собирает новости, заполняет общий промпт и запрашивает метатеги у модели.

    Сценарий вызывается напрямую из Python или через адаптер интерфейса. Ошибка
    отдельной страницы не прекращает пакет; глобальная ошибка конфигурации API
    завершает запуск, поскольку дальнейшие запросы в той же конфигурации не помогут.
    Настройки нейросети передаются готовым ``completion`` или берутся из пресета
    ``auto_news_meta_tags``. ``stop_event`` прерывает перебор между страницами и
    ожидание ответа модели, ``progress_callback`` получает счётчики обработанных
    страниц и ошибок.
    """
    completion = completion or get_completion_preset('auto_news_meta_tags')
    normalized_urls = _normalize_urls(urls)
    template = load_prompt_template(PROMPT_TEMPLATE_NAME)
    print(
        f'[AUTO_NEWS][START][SUCCESS] Запуск обработки страниц: {len(normalized_urls)}.',
        flush=True,
    )
    results: list[AutoNewsMetaTagsResult] = []

    def report() -> None:
        if progress_callback is None:
            return
        error_count = sum(bool(result.error) for result in results)
        progress_callback(
            processed_count=len(results),
            total_count=len(normalized_urls),
            error_count=error_count,
        )

    for index, url in enumerate(normalized_urls, start=1):
        if stop_event is not None and stop_event.is_set():
            print('[AUTO_NEWS][JOB][STOPPED] Получен запрос остановки; оставшиеся страницы не обрабатываются.', flush=True)
            break
        print(f'[AUTO_NEWS][PAGE][START] Обработка страницы {index}/{len(normalized_urls)}.', flush=True)
        title = ''
        try:
            page = fetch_page_content(url)
            title = page.title
            prompt = render_prompt_template(template, {'title': page.title, 'content': page.content})
            # Повторяем запрос при временных сбоях или пустом ответе (до 3 попыток),
            # чтобы единичная сетевая ошибка не роняла обработку страницы.
            answer = completion.run([{'role': 'user', 'content': prompt}], stop_event=stop_event)
            results.append(AutoNewsMetaTagsResult(url=url, title=title, answer=answer.strip(), error=''))
            print(f'[AUTO_NEWS][PAGE][SUCCESS] Страница {index}/{len(normalized_urls)} обработана.', flush=True)
        except OpenAIRequestCancelledError:
            print('[AUTO_NEWS][JOB][STOPPED] Остановка во время ожидания ответа модели.', flush=True)
            break
        except OpenAIConfigurationError:
            print('[AUTO_NEWS][CONFIG][FAILURE] Конфигурация OpenAI API недоступна.', flush=True)
            raise
        except (PageFetchError, PageInputError) as error:
            print(f'[AUTO_NEWS][COLLECT][FAILURE] Страница {index}/{len(normalized_urls)}: {type(error).__name__}.', flush=True)
            results.append(AutoNewsMetaTagsResult(url=url, title=title, answer='', error='Не удалось собрать данные со страницы.'))
        except (OpenAIAPIError, OpenAIInputError, PromptTemplateError, ValueError) as error:
            print(f'[AUTO_NEWS][GENERATE][FAILURE] Страница {index}/{len(normalized_urls)}: {type(error).__name__}.', flush=True)
            results.append(AutoNewsMetaTagsResult(url=url, title=title, answer='', error='Не удалось сформировать метатеги.'))
        except Exception as error:
            print(f'[AUTO_NEWS][PAGE][FAILURE] Страница {index}/{len(normalized_urls)}: {type(error).__name__}.', flush=True)
            results.append(AutoNewsMetaTagsResult(url=url, title=title, answer='', error='Не удалось обработать страницу.'))
        report()

    report()
    successful_count = sum(bool(result.answer) for result in results)
    print(
        f'[AUTO_NEWS][TOTALS][SUCCESS] Успешно: {successful_count}; с ошибками: {len(results) - successful_count}.',
        flush=True,
    )
    return results
