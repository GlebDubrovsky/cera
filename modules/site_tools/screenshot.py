"""Скриншот видимой части страницы в JPEG или base64 через видимый Chrome.

Инструмент независим от FastAPI и доступен для вызова из Python-кода:
``capture_page_screenshot(url)`` возвращает JPEG-байты, а
``capture_page_screenshot_base64(url)`` — готовый ``data:image/jpeg;base64,...``
для передачи в vision-модели. Снимок снимается CDP-командой с умеренным
JPEG-сжатием только видимой области (viewport), поэтому изображение получается
компактным и проходит лимиты vision-провайдеров.

Браузер запускается в видимом окне с теми же HTTP-заголовками, что и
``requests``-слой (``config.config.HEADERS``), и дожидается полной загрузки
страницы перед снимком — это важно для сайтов с защитой от ботов и ленивой
подгрузкой контента.
"""

from __future__ import annotations

import base64
import time
from typing import Any

from config.config import HEADERS

from shared.page_content import validate_public_url

PAGE_LOAD_TIMEOUT_SECONDS = 30
POST_LOAD_SETTLE_SECONDS = 2
IMAGE_MIME = 'image/jpeg'

# Hop-by-hop заголовки не задаются через CDP: ими управляет сам браузер.
_BLOCKED_EXTRA_HEADERS = frozenset({
    'connection', 'host', 'content-length', 'content-encoding',
    'transfer-encoding', 'upgrade', 'keep-alive', 'te', 'trailer',
})


class ScreenshotError(RuntimeError):
    """Страница не загрузилась или её снимок не удалось получить."""


def _chrome_options() -> Any:
    """Собирает опции видимого Chrome с User-Agent из общих заголовков."""
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-gpu')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1366,768')
    user_agent = HEADERS.get('User-Agent')
    if user_agent:
        options.add_argument(f'--user-agent={user_agent}')
    return options


def _create_chrome_driver() -> Any:
    """Запускает видимый Chrome, окно которого остаётся на экране."""
    from selenium import webdriver

    return webdriver.Chrome(options=_chrome_options())


def _extra_http_headers() -> dict[str, str]:
    """Возвращает заголовки для CDP, исключая hop-by-hop значения."""
    return {
        key: value
        for key, value in HEADERS.items()
        if key.lower() not in _BLOCKED_EXTRA_HEADERS
    }


def _apply_headers(driver: Any) -> None:
    """Подмешивает общие HTTP-заголовки в сетевой слой браузера."""
    headers = _extra_http_headers()
    if not headers:
        return
    driver.execute_cdp_cmd('Network.enable', {})
    driver.execute_cdp_cmd('Network.setExtraHTTPHeaders', {'headers': headers})


def _wait_for_page_ready(driver: Any, timeout_seconds: int) -> None:
    """Ждёт полной загрузки страницы и стабилизации ленивого контента."""
    from selenium.webdriver.support.ui import WebDriverWait

    try:
        WebDriverWait(driver, timeout_seconds).until(
            lambda current: current.execute_script('return document.readyState') == 'complete'
        )
    except Exception:
        # readyState не стал complete — снимок всё равно возможен, не роняем сценарий.
        pass
    time.sleep(POST_LOAD_SETTLE_SECONDS)


def _capture_viewport_screenshot(driver: Any) -> bytes:
    """Снимает видимую часть страницы (viewport) через CDP в JPEG.

    Снимок делается CDP-командой ``Page.captureScreenshot`` без
    ``captureBeyondViewport``: захватывается только текущая видимая область
    окна, поэтому изображение получается компактным и не упирается в лимиты
    vision-провайдеров. Если JPEG недоступен, используется PNG; при полном
    отказе CDP снимается обычный скриншот видимой области через Selenium.
    """
    try:
        result = driver.execute_cdp_cmd('Page.captureScreenshot', {
            'format': 'jpeg',
            'quality': 82,
            'fromSurface': True,
        })
        data = result.get('data')
        if data:
            return base64.b64decode(data)
    except Exception:
        pass

    try:
        result = driver.execute_cdp_cmd('Page.captureScreenshot', {
            'format': 'png',
            'fromSurface': True,
        })
        data = result.get('data')
        if data:
            return base64.b64decode(data)
    except Exception:
        pass

    return driver.get_screenshot_as_png()


def capture_page_screenshot(
    url: str,
    *,
    timeout_seconds: int = PAGE_LOAD_TIMEOUT_SECONDS,
) -> bytes:
    """Загружает публичную страницу и возвращает JPEG видимой части.

    Страница открывается в видимом Chrome с общими ``HEADERS``, дожидается
    полной загрузки и стабилизации контента, после чего снимается видимая
    область окна (viewport). Редиректы и непубличные адреса блокируются на
    уровне ``validate_public_url``, а ограничение тайм-аута не даёт зависнуть.
    """
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 120:
        raise ScreenshotError('timeout_seconds должен быть целым числом от 1 до 120.')

    validated_url = validate_public_url(url)
    print('[SCREENSHOT][START] Запуск видимого Chrome для снимка страницы.', flush=True)
    driver = _create_chrome_driver()
    try:
        driver.set_page_load_timeout(timeout_seconds)
        _apply_headers(driver)
        try:
            driver.get(validated_url)
        except Exception as error:
            print(
                f'[SCREENSHOT][FAILURE] Загрузка страницы завершилась с ошибкой '
                f'{type(error).__name__}.',
                flush=True,
            )
            raise ScreenshotError('Не удалось загрузить страницу для скриншота.') from error

        _wait_for_page_ready(driver, timeout_seconds)

        try:
            image_bytes = _capture_viewport_screenshot(driver)
        except Exception as error:
            print(
                f'[SCREENSHOT][FAILURE] Не удалось снять скриншот '
                f'({type(error).__name__}).',
                flush=True,
            )
            raise ScreenshotError('Не удалось получить скриншот страницы.') from error

        if not image_bytes:
            print('[SCREENSHOT][FAILURE] Скриншот пустой.', flush=True)
            raise ScreenshotError('Получен пустой скриншот страницы.')
        print(
            f'[SCREENSHOT][SUCCESS] Скриншот получен: {len(image_bytes)} байт.',
            flush=True,
        )
        return image_bytes
    finally:
        driver.quit()


def capture_page_screenshot_base64(
    url: str,
    *,
    timeout_seconds: int = PAGE_LOAD_TIMEOUT_SECONDS,
) -> str:
    """Возвращает скриншот как ``data:image/jpeg;base64,...`` для vision-запроса."""
    image_bytes = capture_page_screenshot(url, timeout_seconds=timeout_seconds)
    encoded = base64.b64encode(image_bytes).decode('ascii')
    print(
        f'[SCREENSHOT][BASE64][SUCCESS] Изображение закодировано: {len(encoded)} символов base64.',
        flush=True,
    )
    return f'data:{IMAGE_MIME};base64,{encoded}'


__all__ = [
    'ScreenshotError',
    'capture_page_screenshot',
    'capture_page_screenshot_base64',
]
