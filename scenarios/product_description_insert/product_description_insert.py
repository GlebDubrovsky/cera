"""Универсальный сценарий «Вставка описания» в административную панель сайта.

Сценарий выбирает товары со статусом ``description_status = 'target'`` и непустым
``new_description``, авторизуется в админке один раз и вставляет готовый HTML в
редактор каждого товара. После вставки ``description_status`` меняется на
``updated``. Браузер запускается в видимом режиме, остановка проверяется между
товарами. В отличие от Vilmed, результат сохранения не проверяется по селекторам
``save_success``/``save_error``: достаточно завершения перехода страницы.

Движок не привязан к сайту: профиль (селекторы и шаблон страницы редактирования)
передаётся через ``site_config``, а учётные данные — через ``credentials``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from time import sleep
from typing import Any
from urllib.parse import quote

from sqlalchemy import Engine

from shared.site_db import (
    fetch_insert_candidates,
    site_database_engine,
    update_description_status,
)

WAIT_TIMEOUT_SECONDS = 60
BETWEEN_PRODUCTS_DELAY_SECONDS = 1.5
AFTER_TEXT_ENTRY_DELAY_SECONDS = 3.0


class ProductDescriptionInsertStopped(RuntimeError):
    """Сценарий остановлен по запросу интерфейса между операциями."""


def create_visible_chrome() -> Any:
    """Создаёт видимый Chrome и разворачивает окно на весь экран."""
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    options.add_argument('--start-maximized')
    driver = webdriver.Chrome(options=options)
    driver.maximize_window()
    return driver


def _wait_until(driver: Any, timeout: int, stage: str, condition: Callable[[Any], Any]) -> Any:
    from selenium.common.exceptions import TimeoutException
    from selenium.webdriver.support.ui import WebDriverWait

    try:
        return WebDriverWait(driver, timeout).until(condition)
    except TimeoutException:
        print(
            f'[PRODUCT_DESCRIPTION_INSERT][WAIT][FAILURE] Этап: {stage}; '
            f'тайм-аут: {timeout} сек.',
            flush=True,
        )
        raise


def wait_for_page_ready(
    driver: Any, timeout: int = WAIT_TIMEOUT_SECONDS, stage: str = 'page_ready',
) -> None:
    _wait_until(
        driver, timeout, stage,
        lambda browser: browser.execute_script('return document.readyState') == 'complete',
    )


def _wait_for_visible(
    driver: Any, selector: str, timeout: int = WAIT_TIMEOUT_SECONDS,
    stage: str = 'visible_element',
) -> Any:
    from selenium.webdriver.support import expected_conditions as conditions

    return _wait_until(
        driver, timeout, stage,
        conditions.visibility_of_element_located(('css selector', selector)),
    )


def _wait_for_login(
    driver: Any, login_selector: str, timeout: int = WAIT_TIMEOUT_SECONDS,
    stage: str = 'login_completion',
) -> None:
    _wait_until(
        driver, timeout, stage,
        lambda browser: not browser.find_elements('css selector', login_selector),
    )


def focus(driver: Any, element: Any) -> None:
    """Прокручивает элемент в область видимости перед вводом или нажатием."""
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)


def click(driver: Any, element: Any) -> None:
    """Нажимает элемент обычным способом, затем обходит перекрытие оверлеем."""
    from selenium.common.exceptions import ElementClickInterceptedException

    focus(driver, element)
    try:
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script('arguments[0].click();', element)


def login(
    driver: Any,
    selectors: Mapping[str, str],
    timeout: int,
    username: str,
    password_value: str,
) -> None:
    """Авторизуется в админке, если на странице присутствует форма входа."""
    wait_for_page_ready(driver, timeout, stage='login_page_load')
    login_fields = driver.find_elements('css selector', selectors['input_login'])
    if not login_fields:
        return
    login_input = _wait_for_visible(
        driver, selectors['input_login'], timeout, stage='login_username',
    )
    password = _wait_for_visible(
        driver, selectors['input_password'], timeout, stage='login_password',
    )
    focus(driver, login_input)
    login_input.clear()
    login_input.send_keys(username)
    focus(driver, password)
    password.clear()
    password.send_keys(password_value)
    submit = _wait_for_visible(
        driver, selectors['button_login'], timeout, stage='login_submit',
    )
    click(driver, submit)
    wait_for_page_ready(driver, timeout, stage='login_redirect')
    _wait_for_login(driver, selectors['input_login'], timeout, stage='login_completion')


def _insert_product(
    driver: Any,
    product_id: Any,
    new_description: str,
    selectors: Mapping[str, str],
    edit_template: str,
    timeout: int,
) -> None:
    """Открывает страницу товара, вставляет описание и сохраняет форму."""
    url = edit_template.format(product_id=quote(str(product_id), safe=''))
    driver.get(url)
    wait_for_page_ready(driver, timeout, stage='product_page_load')
    detail_tab = _wait_for_visible(driver, selectors['detail_tab'], timeout, stage='detail_tab')
    click(driver, detail_tab)
    html_mode = _wait_for_visible(driver, selectors['html_mode'], timeout, stage='html_mode_toggle')
    click(driver, html_mode)
    textarea = _wait_for_visible(driver, selectors['html_textarea'], timeout, stage='html_textarea')
    focus(driver, textarea)
    textarea.clear()
    textarea.send_keys(new_description)
    # Редактор админки может ещё обрабатывать ввод; пауза перед сохранением.
    sleep(AFTER_TEXT_ENTRY_DELAY_SECONDS)
    save = _wait_for_visible(driver, selectors['save'], timeout, stage='save_button')
    click(driver, save)
    wait_for_page_ready(driver, timeout, stage='save_page_transition')


def run_product_description_insert(
    site_config: Mapping[str, object] | None = None,
    credentials: Mapping[str, str] | None = None,
    *,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[..., None] | None = None,
    driver_factory: Callable[[], Any] = create_visible_chrome,
    delay_seconds: float = BETWEEN_PRODUCTS_DELAY_SECONDS,
    wait_timeout_seconds: int = WAIT_TIMEOUT_SECONDS,
) -> dict[str, int | str]:
    """Вставляет готовые описания во все подходящие товары.

    Публичный entry point, доступный и из кода, и через HTTP-адаптер. Селекторы
    и шаблон страницы берутся из ``site_config``, а учётные данные — из
    ``credentials`` (``authorization_page``, ``login``, ``password``).
    """
    print('[PRODUCT_DESCRIPTION_INSERT][START][SUCCESS] Запуск вставки описаний.', flush=True)
    report = progress_callback or (lambda **_: None)
    if site_config is None:
        raise ValueError('Для вставки описания требуется конфигурация сайта.')
    credentials = credentials or {}
    username = str(credentials.get('login', '') or '').strip()
    password_value = str(credentials.get('password', '') or '')
    authorization_page = str(credentials.get('authorization_page', '') or '').strip()
    if not username or not password_value:
        raise RuntimeError('Не заданы login и password в credentials.')
    if not authorization_page:
        raise RuntimeError('Не задана authorization_page в credentials.')

    cancellation = stop_event or threading.Event()
    selectors: Mapping[str, str] = {
        'input_login': str(site_config['input_login']),
        'input_password': str(site_config['input_password']),
        'button_login': str(site_config['button_login']),
        'detail_tab': str(site_config['detail_tab']),
        'html_mode': str(site_config['html_mode']),
        'html_textarea': str(site_config['html_textarea']),
        'save': str(site_config['save']),
    }
    edit_template = str(site_config['template_edit_product_page'])
    products_table = str(site_config.get('products_table', 'products'))
    domain = str(site_config.get('domain', ''))
    print(
        f'[PRODUCT_DESCRIPTION_INSERT][CONFIG][SUCCESS] Профиль {domain}; таблица: {products_table}.',
        flush=True,
    )

    engine: Engine = site_database_engine(site_config, 'PRODUCT_DESCRIPTION_INSERT')
    try:
        with engine.connect() as connection:
            products = fetch_insert_candidates(connection, products_table)

        candidate_count = len(products)
        processed_count = 0
        error_count = 0
        report(
            total_count=candidate_count,
            candidate_count=candidate_count,
            processed_count=0,
            error_count=0,
            message=f'Подходящих товаров для вставки: {candidate_count}.',
        )
        print(
            f'[PRODUCT_DESCRIPTION_INSERT][TOTAL][INFO] Подходящих товаров: {candidate_count}.',
            flush=True,
        )
        if candidate_count == 0:
            print(
                '[PRODUCT_DESCRIPTION_INSERT][FINISH][SUCCESS] Нет товаров для вставки.',
                flush=True,
            )
            return {
                'status': 'completed', 'total_count': candidate_count,
                'candidate_count': 0, 'processed_count': 0, 'error_count': 0,
            }

        driver = driver_factory()
        try:
            driver.get(authorization_page)
            login(driver, selectors, wait_timeout_seconds, username, password_value)
            for index, product in enumerate(products, start=1):
                if cancellation.is_set():
                    break
                url = str(product['url']).strip()
                processed_count += 1
                print(
                    f'[PRODUCT_DESCRIPTION_INSERT][PRODUCT][START] '
                    f'Товар {index}/{candidate_count}; url={url}.', flush=True,
                )
                try:
                    product_id = product['product_id']
                    new_description = product['new_description']
                    if product_id is None or not str(product_id).strip():
                        raise ValueError('Не задан product_id.')
                    if not isinstance(new_description, str) or not new_description.strip():
                        raise ValueError('HTML-описание пустое.')
                    _insert_product(
                        driver, product_id, new_description, selectors,
                        edit_template, wait_timeout_seconds,
                    )
                    with engine.begin() as connection:
                        update_description_status(connection, products_table, url, 'updated')
                    print(
                        f'[PRODUCT_DESCRIPTION_INSERT][PRODUCT][SUCCESS] '
                        f'Товар {index}/{candidate_count}; url={url}; статус updated.', flush=True,
                    )
                except Exception as error:
                    error_count += 1
                    print(
                        f'[PRODUCT_DESCRIPTION_INSERT][PRODUCT][FAILURE] '
                        f'Товар {index}/{candidate_count}; url={url}; '
                        f'ошибка: {type(error).__name__}.', flush=True,
                    )
                report(
                    total_count=candidate_count,
                    candidate_count=candidate_count,
                    processed_count=processed_count,
                    error_count=error_count,
                    message=(
                        f'Обработано {processed_count}/{candidate_count}; '
                        f'ошибок: {error_count}.'
                    ),
                )
                if index < candidate_count and cancellation.wait(delay_seconds):
                    break
        finally:
            driver.quit()
    finally:
        engine.dispose()

    final_status = 'stopped' if cancellation.is_set() else 'completed'
    print(
        f'[PRODUCT_DESCRIPTION_INSERT][FINISH]'
        f'[{"STOPPED" if final_status == "stopped" else "SUCCESS"}] '
        f'Обработано: {processed_count}; ошибок: {error_count}; выбрано: {candidate_count}.',
        flush=True,
    )
    return {
        'status': final_status,
        'total_count': candidate_count,
        'candidate_count': candidate_count,
        'processed_count': processed_count,
        'error_count': error_count,
    }


__all__ = ['ProductDescriptionInsertStopped', 'run_product_description_insert']
