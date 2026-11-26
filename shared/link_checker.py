"""Проверка доступности URL без загрузки тела ответа."""

from __future__ import annotations

import time

import requests
from requests.exceptions import RequestException

MAX_RETRIES = 5
RETRY_DELAY_SECONDS = 2


def check_link(url: str, headers: dict[str, str]) -> bool:
    """Проверяет, отвечает ли URL кодом 200, с повторами при сетевых сбоях."""
    print('[CHECK_LINKS][START][INFO] Проверка доступности ссылки.', flush=True)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.head(url, headers=headers, timeout=10)
        except RequestException as error:
            print(
                f'[CHECK_LINKS][RETRY][FAILURE] Попытка {attempt}/{MAX_RETRIES}: {type(error).__name__}.',
                flush=True,
            )
        else:
            if response.status_code == 200:
                print('[CHECK_LINKS][FINISH][SUCCESS] Ссылка доступна.', flush=True)
                return True
            print(
                f'[CHECK_LINKS][RETRY][FAILURE] Попытка {attempt}/{MAX_RETRIES}: HTTP {response.status_code}.',
                flush=True,
            )
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY_SECONDS)
    print('[CHECK_LINKS][FINISH][FAILURE] Ссылка недоступна.', flush=True)
    return False
