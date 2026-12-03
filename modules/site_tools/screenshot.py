"""Полный скриншот страницы в PNG или base64 через headless Chrome.

Инструмент независим от FastAPI и доступен для вызова из Python-кода:
``capture_page_screenshot(url)`` возвращает PNG-байты, а
``capture_page_screenshot_base64(url)`` — готовый ``data:image/png;base64,...``
для передачи в vision-модели.
"""

from __future__ import annotations

import base64

from shared.page_content import validate_public_url

PAGE_LOAD_TIMEOUT_SECONDS = 30
IMAGE_MIME = 'image/png'


class ScreenshotError(RuntimeError):
    """Страница не загрузилась или её снимок не удалось получить."""


def _build_headless_chrome():
    """Создаёт headless Chrome, не оставляя окно на экране пользователя."""
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    options.add_argument('--headless=new')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-gpu')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1366,768')
    return webdriver.Chrome(options=options)


def capture_page_screenshot(
    url: str,
    *,
    timeout_seconds: int = PAGE_LOAD_TIMEOUT_SECONDS,
) -> bytes:
    """Загружает публичную страницу и возвращает PNG полного скриншота.

    Редиректы и непубличные адреса блокируются на уровне ``validate_public_url``,
    а ограничение тайм-аута не даёт зависнуть на медленном сайте.
    """
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 120:
        raise ScreenshotError('timeout_seconds должен быть целым числом от 1 до 120.')

    validated_url = validate_public_url(url)
    print('[SCREENSHOT][START] Создание headless Chrome для снимка страницы.', flush=True)
    driver = _build_headless_chrome()
    try:
        driver.set_page_load_timeout(timeout_seconds)
        try:
            driver.get(validated_url)
        except Exception as error:
            print(
                f'[SCREENSHOT][FAILURE] Загрузка страницы завершилась с ошибкой '
                f'{type(error).__name__}.',
                flush=True,
            )
            raise ScreenshotError('Не удалось загрузить страницу для скриншота.') from error

        try:
            image_bytes = driver.get_full_page_screenshot_as_png()
        except Exception as error:
            print(
                f'[SCREENSHOT][FAILURE] Не удалось снять полный скриншот '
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
    """Возвращает скриншот как ``data:image/png;base64,...`` для vision-запроса."""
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
