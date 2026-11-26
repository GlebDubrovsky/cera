"""Независимый от FastAPI клиент для четырёх API XMLStock."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import requests

from modules.xmlstock.settings import XMLStockConfigurationError, get_settings
from modules.xmlstock.validation import ENDPOINTS, XMLStockInputError, validate_request

MAX_RESPONSE_BYTES = 10 * 1024 * 1024
MAX_BATCH_PHRASES = 1000


class XMLStockAPIError(RuntimeError):
    """Сетевой сбой или непригодный ответ сервиса XMLStock."""


def request_xmlstock(
    tool: str,
    params: dict[str, Any],
    *,
    output_format: str = 'xml',
    method: str = 'GET',
) -> dict[str, Any]:
    """Выполняет запрос к одному из фиксированных API-инструментов XMLStock.

    Аргументы запроса передаются через ``params``; учётные данные загружаются
    только из серверного окружения. Результат содержит статус и тело ответа,
    поэтому JSON, XML и HTML можно обработать вызывающим сценарием самостоятельно.
    """
    print('[XMLSTOCK][VALIDATION][START] Проверка инструмента и параметров запроса.', flush=True)
    normalized, selected_format, selected_method = validate_request(tool, params, output_format, method)
    settings = get_settings()
    endpoint = ENDPOINTS[tool].format(format=selected_format)
    request_params = {'user': settings.user, 'key': settings.key, **normalized}

    print(f'[XMLSTOCK][REQUEST][START] Отправка запроса к инструменту {tool}.', flush=True)
    try:
        if selected_method == 'GET':
            response = requests.get(
                endpoint,
                params=request_params,
                timeout=settings.timeout_seconds,
                allow_redirects=False,
            )
        else:
            response = requests.post(
                endpoint,
                data=request_params,
                timeout=settings.timeout_seconds,
                allow_redirects=False,
            )
        body_bytes = response.content
        if len(body_bytes) > MAX_RESPONSE_BYTES:
            print('[XMLSTOCK][RESPONSE][FAILURE] Ответ превысил допустимый размер.', flush=True)
            raise XMLStockAPIError('Ответ XMLStock превышает допустимый размер 10 МБ.')
        body = response.text
    except requests.RequestException as error:
        print(f'[XMLSTOCK][REQUEST][FAILURE] Сетевой запрос завершён ошибкой {type(error).__name__}.', flush=True)
        raise XMLStockAPIError('Не удалось связаться с XMLStock.') from None

    # Защищаем даже ошибочный текстовый ответ провайдера от случайного отражения
    # учётных данных в UI или вызывающем сценарии.
    for credential in (settings.key, settings.user):
        if len(credential) >= 4:
            body = body.replace(credential, '[скрыто]')

    print(
        f'[XMLSTOCK][RESPONSE][SUCCESS] Получен ответ со статусом {response.status_code} '
        f'({len(body_bytes)} байт).',
        flush=True,
    )
    return {
        'tool': tool,
        'method': selected_method,
        'format': selected_format,
        'status_code': response.status_code,
        'content_type': response.headers.get('content-type', 'application/octet-stream'),
        'body': body,
    }


def request_xmlstock_batch(
    tool: str,
    phrases: Sequence[str],
    params: dict[str, Any] | None = None,
    *,
    output_format: str = 'xml',
    method: str = 'GET',
) -> dict[str, Any]:
    """Run one validated XMLStock request per phrase, preserving item-level failures.

    ``params`` contains only optional tool settings; each phrase supplies ``query``.
    Wordstat's ``regionsTree`` is intentionally excluded because it is a queryless
    reference request rather than a search phrase operation.
    """
    if isinstance(phrases, (str, bytes)) or not isinstance(phrases, Sequence):
        raise XMLStockInputError('Список фраз должен быть последовательностью строк.')
    if not phrases:
        raise XMLStockInputError('Добавь хотя бы одну фразу.')
    if len(phrases) > MAX_BATCH_PHRASES:
        raise XMLStockInputError(f'В одном запуске можно обработать не более {MAX_BATCH_PHRASES} фраз.')
    if any(not isinstance(phrase, str) or not phrase.strip() for phrase in phrases):
        raise XMLStockInputError('Список должен содержать только непустые фразы.')
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise XMLStockInputError('Параметры запроса должны быть объектом.')
    if 'query' in params:
        raise XMLStockInputError('Передавай поисковые запросы только через список фраз.')
    if tool == 'yandex_wordstat' and params.get('pagetype', 'words') == 'regionsTree':
        raise XMLStockInputError('regionsTree выполняется отдельно и не принимает список фраз.')

    # Validate tool-wide options once before making any network calls. Query-specific
    # validation still runs for each phrase inside request_xmlstock.
    validate_request(tool, {**params, 'query': 'batch validation'}, output_format, method)

    print(f'[XMLSTOCK][BATCH][START] Подготовлено фраз: {len(phrases)}.', flush=True)
    results: list[dict[str, Any]] = []
    succeeded = failed = 0
    for index, phrase in enumerate(phrases, start=1):
        try:
            response = request_xmlstock(
                tool,
                {**params, 'query': phrase.strip()},
                output_format=output_format,
                method=method,
            )
            is_success = 200 <= response['status_code'] < 300
            result: dict[str, Any] = {'phrase': phrase.strip(), 'ok': is_success, 'response': response}
            if is_success:
                succeeded += 1
                status = 'SUCCESS'
            else:
                failed += 1
                status = 'FAILURE'
        except (XMLStockAPIError, XMLStockInputError) as error:
            result = {'phrase': phrase.strip(), 'ok': False, 'error': str(error)}
            failed += 1
            status = 'FAILURE'
        results.append(result)
        print(f'[XMLSTOCK][BATCH][{status}] Обработана фраза {index} из {len(phrases)}.', flush=True)

    print(
        f'[XMLSTOCK][BATCH][FINISH] Успешно: {succeeded}; с ошибкой: {failed}.',
        flush=True,
    )
    return {
        'tool': tool,
        'total': len(phrases),
        'succeeded': succeeded,
        'failed': failed,
        'results': results,
    }


__all__ = [
    'MAX_BATCH_PHRASES',
    'XMLStockAPIError',
    'XMLStockConfigurationError',
    'XMLStockInputError',
    'request_xmlstock',
]
