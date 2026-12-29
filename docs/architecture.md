# Карта архитектуры проекта

Этот файл описывает **текущее расположение кода и основные точки расширения**. Правила разработки и обязательные ограничения находятся в `AGENTS.md`. При расхождении с этой картой сначала сверяйся с фактическим кодом. Файлы в `.workai/plans/` — планы работ, а не гарантированное описание реализованного состояния.

## Структура верхнего уровня

| Путь | Назначение |
|---|---|
| `main.py` | Создание FastAPI-приложения, подключение статических файлов и агрегированного роутера. |
| `api/routers/` | HTTP/UI-адаптеры: принимают запрос, преобразуют ввод/вывод и вызывают логику приложения. Здесь не размещается основная логика возможностей. |
| `modules/` | Функциональные возможности продукта, сгруппированные по назначению или сервису. Ядро должно иметь вызываемую из Python точку входа и не зависеть от FastAPI. |
| `shared/` | Общие инфраструктурные компоненты и утилиты, которые действительно используются несколькими возможностями. Это не место для логики, специфичной одной функции продукта. |
| `scenarios/` | Кодовые сценарии, координирующие функциональные модули и общие утилиты через Python-точки входа; содержит сценарии NEWS, заполнения анонсов, основного текста и менеджера ссылок для поддерживаемых сайтов (almamed, lorshop, gnkmed, riester) и обработки таблицы Vilmed в `scenarios/vilmed_product_desc/`. |
| `config/` | Общая конфигурация приложения. Настройки конкретной возможности или сервиса хранятся рядом с её кодом. Секреты читаются из окружения; не записывать их в документацию. |
| `tests/` | Автоматические тесты и отдельно расположенные ручные инструменты запуска. |
| `templates/`, `static/` | HTML-шаблоны и статические ресурсы пользовательского интерфейса. |
| `worksheets/`, `sources/` | Рабочие таблицы и исходные данные, используемые некоторыми операциями. Не считать их Python-пакетами. |
| `temp_files/` | Каталог временных результатов; создаётся или используется во время работы приложения. Не хранить в нём исходный код. |

## Текущие функциональные пакеты

### `modules/xmlriver/`

- `service.py:run_module` — общий программный запуск XMLRiver-возможности; проверяет фразы, настройки и геолокацию, затем вызывает функцию из реестра. `settings` и `location_code` необязательны: без них XMLRiver использует кабинетные параметры; локация сверяется со справочником России и передаётся как `regions`, `lr` или `loc`. Для TOP выдачи доступны ID `serp` (Yandex) и `google_serp` (Google).
- `registry.py` — сопоставляет идентификаторы `frequency`, `popular`, `serp`, `google_serp` с функциями сбора данных.
- `xmlriver_frequency.py`, `xmlriver_popular.py`, `xmlriver_serp.py`, `xmlriver_google_serp.py` — реализации отдельных операций с XMLRiver.
- `options.py`, `locations.py`, `locations.json` — описания совместимых параметров и отдельные российские справочники геолокаций Wordstat/Yandex и Google.
- `settings.py` — настройки XMLRiver; простой режим интерфейса не передаёт overrides и использует настройки кабинета.
- `export.py` — формирование XLSX-результатов; для частотности из XLSX добавляет столбцы `total_value`/`phrasal_value` к исходной таблице, не перестраивая её.
- `api/routers/xmlriver.py` — HTTP-адаптер с job-моделью: `POST /api/xmlriver/{module_id}/start`, `/stop` и `GET /status` запускают модуль через общий `JobManager` (прогресс в SSE), а `GET /download/xmlriver/{module_id}/{request_id}` отдаёт XLSX. Вкладки переключаются между простым/детальным режимами; `GET /api/xmlriver/options/{module_id}` отдаёт совместимые поля и российские геолокации, а `POST /api/xmlriver/google_serp` принимает JSON для внутренних клиентов.

- `modules/xmlriver/service.py:run_module` дополнительно принимает `progress_callback` и `stop_event`, которые передаются функциям сбора: счётчики обновляются между фразами, а остановка прерывает перебор между фразами.

Для прямого вызова из другого Python-кода используй `modules.xmlriver.service.run_module`, например `run_module("google_serp", phrases, top_n=20, location_code=2643)`. `settings` и `location_code` можно опустить — тогда значения берутся из кабинета XMLRiver.

### `modules/relevance_analyzer/`

- `service.py:run_analysis` — публичный вход для прямого Python-вызова; принимает проверенную конфигурацию и возвращает объект `Relevance` с рассчитанной статистикой. Для каждого запуска автоматически применяет `RELEVANCE_EXCLUDED_WORDS` из `config/config.py`; `list_words` может дополнять этот список для программных вызовов.
- `config_input.py` — чтение исходного TXT-формата и JSON-конфигураций.
- `relevance.py`, `text_analyzer.py`, `morph.py`, `stopwords.py` — независимое от FastAPI ядро анализа и нормализации.
- `export.py:export_xlsx` — формирует пять XLSX-отчётов; строки экранируются от формул.
- `api/routers/relevance_analyzer.py` — веб-адаптер ручного запуска и скачивания ZIP-архива; оба режима сохраняют один состав архива.

Для прямого анализа списка сайтов вызывай `modules.relevance_analyzer.run_analysis(config)`. Для поиска конкурентов через SERP используй `scenarios.run_relevance_from_serp(config, search_engine="yandex"|"google", location_code=..., top_n=10|20|30)`. Сценарий исключает агрегаторы из `RELEVANCE_AGGREGATOR_DOMAINS`, дубли, целевую страницу и некорректные URL; если остаётся меньше пяти конкурентов, завершает запуск с `RelevanceSERPError`. Веб-путь: `/relevance-analyzer` (список сайтов) или `/relevance-analyzer/serp` (поиск по фразе) → общий экспорт пяти XLSX в ZIP.

### `modules/openai_api/`

- `service.py:chat_completion` — публичный независимый от FastAPI клиент OpenAI Chat Completions; поддерживает выбор `provider_id` и модели, сохраняя настройки температуры, токенов и reasoning. Поле `content` допускает обычный текст или список мультимодальных блоков `text`/`image_url` для vision-моделей; `image_url.url` принимает публичный URL или `data:image/...;base64,...`.
- `retry.py:chat_completion_with_retries` — общий обёрточный инструмент с ограниченным экспоненциальным ожиданием: повторяет временные сетевые/серверные ошибки и ответы, отклонённые переданным валидатором; постоянные ошибки API, конфигурации и входных данных не повторяет.
- `completion_options.py:CompletionOptions` — единый носитель настроек вызова нейросети (провайдер, модель, температура, токены, число попыток, задержки и таймаут). Метод `run()` вызывает `chat_completion_with_retries`, а пресеты `COMPLETION_PRESETS` задают значения по умолчанию по имени задачи; `completion_from_parts()` собирает объект из полей формы. Все сценарии с нейросетью принимают `completion: CompletionOptions | None` и берут пресет при его отсутствии.
- `service.py:list_models` — получает доступные модели из OpenAI-совместимого endpoint `/models` с серверным ключом.
- `settings.py:list_providers` — читает список провайдеров и их безопасные для UI названия/модели по умолчанию из окружения; ключи остаются только на сервере.
- `api/routers/openai_api.py` — REST-адаптер настроек провайдеров и моделей плюс `POST /api/openai/chat/completions`; сетевые вызовы выполняются вне event loop.
- `templates/dashboard.html` — форма выбора провайдера и загружаемых у него моделей, настройки температуры/токенов/reasoning и системной инструкции.

Для одного провайдера совместимы переменные `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`; адрес PlusVibe API задаётся как `https://plusvibeapi.ru/v1`. Для нескольких провайдеров укажи идентификаторы через `OPENAI_PROVIDERS=plusvibeapi,other`, выбери `OPENAI_DEFAULT_PROVIDER=plusvibeapi` и задай для каждого префикс `OPENAI_PROVIDER_<ID>_` с полями `API_KEY`, `BASE_URL`, `MODEL`, необязательно `NAME`. В Python вызывай `modules.openai_api.chat_completion(messages, provider_id="plusvibeapi", model="...")` для одиночного запроса или `modules.openai_api.chat_completion_with_retries(messages, response_validator=..., provider_id="plusvibeapi", model="...")` для ограниченных повторов и проверки текста ответа; доступные модели можно получить через `modules.openai_api.list_models("plusvibeapi")`. Ключи хранятся только в `.env` на сервере.

### `modules/xmlstock/`

- `service.py:request_xmlstock` — публичный независимый от FastAPI клиент одного инструмента; возвращает HTTP-статус, тип содержимого и тело ответа.
- `service.py:request_xmlstock_batch` — публичная последовательная обработка списка до 1000 фраз с отдельным результатом или ошибкой для каждой; использует общий клиент и сохраняет частичные результаты.
- `validation.py` — фиксированные endpoint, режимы, HTTP-методы и документированные параметры с проверкой форматов и диапазонов.
- `settings.py` — читает `XMLSTOCK_USER`, `XMLSTOCK_KEY` и `XMLSTOCK_TIMEOUT_SECONDS` из серверного окружения; учётные данные не передаются из браузера и не выводятся в логах.
- `api/routers/xmlstock.py` — REST-адаптер одиночного `POST /api/xmlstock/{tool}` и пакетного multipart `POST /api/xmlstock/{tool}/batch`; XLSX разбирается через общий `shared.phrase_import`.
- `templates/dashboard.html` — вкладки четырёх инструментов с переключением упрощённого/детального режима, textarea и загрузкой XLSX; результаты отображаются отдельно для каждой фразы.

Для прямого вызова из Python используй `modules.xmlstock.request_xmlstock(tool, params, output_format=..., method=...)` для одного запроса или `modules.xmlstock.request_xmlstock_batch(tool, phrases, params, output_format=..., method=...)` для списка. XML Proxy поддерживает GET/POST; остальные инструменты — GET. Wordstat всегда возвращает JSON, а `regionsTree` остаётся одиночным запросом без фразы. API следует выставлять только во внутреннюю/доверенную сеть, так как запросы расходуют квоту аккаунта.

### `modules/vilmed/`

- `overspam.py:overspam_vilmed` — обрабатывает загруженный XLSX и ищет совпадения по справочнику PostgreSQL; возвращает DataFrame для XLSX-выгрузки.
- `repository.py` — импортирует лист `Готовый список ID` из `worksheets/work_vilmed.xlsx` и читает `vilmed_reference_categories`; по умолчанию импорт разрешён только в пустую таблицу, явная замена выполняется атомарно.
- `import_reference.py` — отдельная CLI-команда для импорта справочного листа; при старте приложения не запускается.
- `import_workbook.py` — переносит пять остальных листов книги в отдельные таблицы; каждую таблицу заполняет транзакционно, а уже непустые пропускает без замены данных.
- `migrations/versions/0001_*.py` создаёт таблицу справочника, а `0002_*.py` — отдельные таблицы для `Плитка тегов`, `categories_id`, `bar_tags`, `menu_categories` и `all_products`.
- `category_menu.py:update_cat_menu_vilmed` — бизнес-операция пока продолжает обновлять рабочий XLSX; перенос листа в БД не переводит эту операцию автоматически.
- `api/routers/vilmed.py` — HTTP-адаптер для операций Vilmed; передаёт общую БД-фабрику в `overspam_vilmed`.

### `modules/site_tools/`

- `bar_tags.py:link_selection_bar_tags` — основная функция обработки bar tags.
- `open_links.py:open_links_in_browser` — открытие переданного списка ссылок в системном браузере; интерфейс предоставляется через API и шаблон, отдельное администрирование функции не требуется.
- `url_status_checker.py:check_url` — выполняет потоковый GET одного публичного HTTP(S)-URL и возвращает открытый `requests.Response`; вызывающий код закрывает его после чтения нужных полей.
- `url_status_checker.py:check_urls` — проверяет URL по очереди, возвращает HTTP-код или `ERROR`, повторяет сетевые ошибки и временные коды; принимает событие остановки и callback прогресса.
- `url_status_checker.py:write_results_xlsx` — сохраняет результаты `url` / `status_code` в XLSX, экранируя значения, которые Excel мог бы интерпретировать как формулы.
- `screenshot.py:capture_page_screenshot` — универсальный инструмент полного скриншота страницы через headless Chrome; возвращает PNG-байты. `capture_page_screenshot_base64` дополнительно кодирует снимок в `data:image/png;base64,...` для vision-моделей. URL проверяется на публичность перед загрузкой.
- `update_sheet_bar_tags.py:main` — отдельный процесс обновления таблицы bar tags; перед повторным использованием проверь его входы, побочные эффекты и фактический способ запуска.
- `api/routers/site_tools.py` — адаптеры для запуска проверки статусов как фоновой задачи, SSE-логов, прогресса/остановки и скачивания XLSX; UI показывает таблицу только при числе входных ссылок не более 300.

Существующий код развивается неравномерно: не все старые функции уже оформлены как самостоятельные модули с полным контрактом. При добавлении нового функционала следуй правилам `AGENTS.md`, не копируя автоматически устройство legacy-файлов.

### `scenarios/auto_news_meta_tags.py`

- `run_auto_news_meta_tags(urls, completion=None, *, stop_event=None, progress_callback=None)` — публичный сценарий: получает список URL, собирает заголовок и основной текст через `shared.page_content`, подставляет их в `shared/prompts/prompt_auto_news_meta_tags.md`, вызывает нейросеть через `CompletionOptions.run` и возвращает результат отдельно для каждой страницы; поддерживает остановку между страницами и счётчики прогресса.
- `api/routers/auto_news_meta_tags.py` — интерфейсный адаптер job-модели: `/auto-landings/meta-tags-news/start` (запуск), `/stop`, `/status`; успешные ответы сохраняются как отдельные TXT-файлы с безопасными именами по заголовкам и выдаются одним ZIP-архивом через `/download/auto-landings/meta-tags-news/{request_id}`.
- `templates/dashboard.html` — карточка «Авто лендинги» и вкладка «Мета-теги NEWS» на универсальном контроллере запуска с выбором поставщика, модели, температуры, токенов, попыток и таймаута.

### `scenarios/product_anons_maker/`

- `product_anons_maker.py:run_product_anons_maker(...)` — универсальный публичный сценарий подготовки товарных анонсов, не привязанный к конкретному сайту. Принимает необязательный `site_config` (профиль сайта из `SITE_CONFIGS`): если он не передан, профиль подбирается по домену через `_site_config`. Дополнительно принимает `stop_event` и `progress_callback`, чтобы интерфейс мог останавливать обработку и показывать прогресс.
- `get_product_id.py:get_product_id` — извлечение идентификатора товара по логике конкретного домена.
- `api/routers/product_anons_maker.py` — HTTP-адаптер заполнения анонсов; маршрут параметризован сайтом (`/{site}/product-anons-maker`), выбирает проектный сценарий по словарю `SITE_RUNNERS` (almamed, lorshop, gnkmed, riester), запускает его через общий `JobManager`, отдаёт состояние, принимает остановку и формирует TXT-файл после успешного завершения.
- `templates/dashboard.html` — карточки ALMAMED, LORSHOP, GNKMED и RIESTER блокируют повторный запуск, показывают состояние/прогресс, предоставляют остановку и подключают этапный SSE-журнал.

### `scenarios/almamed/`

- `almamed_product_anons_maker.py:run_almamed_product_anons_maker(...)` — проектный сценарий подготовки анонсов для almamed.su; читает профиль `SITE_CONFIGS['almamed']` и передаёт его универсальному `run_product_anons_maker` как `site_config`. Пока не содержит собственной логики, но в дальнейшем здесь появятся проектные особенности, отличающие almamed от других сайтов.
- `almamed_category_text_maker.py:run_almamed_category_text_maker(...)` — проектный сценарий заполнения основного текста для almamed.su; читает профиль `SITE_CONFIGS['almamed']` и передаёт его универсальному `run_category_text_maker` как `site_config`.

### `scenarios/lorshop/`

- `lorshop_product_anons_maker.py:run_lorshop_product_anons_maker(...)` — проектный сценарий подготовки анонсов для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_anons_maker` как `site_config`.
- `lorshop_category_text_maker.py:run_lorshop_category_text_maker(...)` — проектный сценарий заполнения основного текста для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_category_text_maker` как `site_config`.
- `lorshop_link_manager.py:run_lorshop_link_manager(urls, action, ...)` — проектный сценарий менеджера ссылок для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_link_manager` как `site_config`.
- `lorshop_link_checker.py:run_lorshop_link_checker(...)` — проектный сценарий проверки ссылок для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_link_checker` как `site_config`.
- `lorshop_product_page_parser.py:run_lorshop_product_page_parser(...)` — проектный сценарий получения данных со страниц товаров для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_page_parser` как `site_config`.
- `lorshop_product_keywords.py:run_lorshop_product_keywords(...)` — проектный сценарий генерации ключевых фраз для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_keywords` как `site_config`.
- `lorshop_product_serp.py:run_lorshop_product_serp(worker_count, ...)` — проектный сценарий сбора SERP для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_serp` как `site_config`.
- `lorshop_product_relevance.py:run_lorshop_product_relevance(worker_count, ...)` — проектный сценарий расчёта релевантности для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_relevance` как `site_config`.
- `lorshop_product_words_selection.py:run_lorshop_product_words_selection(...)` — проектный сценарий отбора важных слов для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_words_selection` как `site_config`.
- `lorshop_product_description.py:run_lorshop_product_description(...)` — проектный сценарий генерации описания для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_description` как `site_config`.
- `lorshop_product_description_insert.py:run_lorshop_product_description_insert(...)` — проектный сценарий вставки описания для lorshop.ru; читает профиль `SITE_CONFIGS['lorshop']` и передаёт его универсальному `run_product_description_insert` как `site_config`.

### `scenarios/link_manager/`

- `link_manager.py:run_link_manager(urls, action, ...)` — универсальный публичный сценарий «Менеджер ссылок», не привязанный к сайту. Принимает список URL и действие `add`/`remove`. Для `add` проверяет каждую ссылку (до пяти попыток с растущим интервалом через `modules.site_tools.url_status_checker`), делит её на категорийную или продуктовую по числу слэшей в адресе (`category_slash_count`/`product_slash_count` из профиля) и добавляет в таблицы `categories_table`/`products_table` выделенной базы `database_name`, если записи ещё нет. Для `remove` удаляет найденные URL. Имена базы и таблиц берутся из профиля `SITE_CONFIGS`; между ссылками пауза 2 секунды, остановка проверяется между итерациями.
- `api/routers/link_manager.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/link-manager`), принимает текст ссылок или XLSX-файл с колонкой `url` (разбор через `shared.phrase_import.parse_urls`), запускает проектный сценарий через `JobManager` и возвращает сводку обработки.
- `templates/dashboard.html` — вкладка «Менеджер ссылок» в карточках LORSHOP, GNKMED и RIESTER с textarea, загрузкой XLSX, кнопками «Добавление»/«Удаление», выбором числа потоков, остановкой и прогрессом.

### `scenarios/link_checker/`

- `link_checker.py:run_link_checker(site_config, scope='all', worker_count=5, ...)` — универсальный публичный сценарий «Проверка ссылок», не привязанный к сайту. Читает ссылки из таблиц `categories_table`/`products_table` выделенной базы `database_name` (по `scope` можно ограничить проверку категориями или товарами), проверяет каждую на работоспособность (до пяти попыток с растущим интервалом через `modules.site_tools.url_status_checker.get_url_status`) параллельно в `worker_count` потоков (сетевая проверка — в воркерах через `shared.parallel_tasks.iter_parallel_tasks`) и записывает результат в столбец `status_url` для каждой ссылки (фактический HTTP-код или 0 для недоступных). Запись в базу и прогресс идут последовательно в управляющем потоке. Работа с базой идёт через `shared.site_db`.
- `api/routers/link_checker.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/link-checker`), принимает `scope` (`all`/`categories`/`products`) и `worker_count` (1–10), запускает проектный сценарий через `JobManager` и возвращает сводку (проверено/рабочих/битых).
- `templates/dashboard.html` — вкладка «Проверка ссылок» в карточках LORSHOP, GNKMED и RIESTER с выбором проверяемых ссылок (категории/товары) и числа потоков, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_page_parser/`

- `product_page_parser.py:run_product_page_parser(site_config, ...)` — универсальный публичный сценарий «Получение данных со страницы», не привязанный к сайту. Читает продуктовые ссылки с пустым `product_id` из таблицы `products_table` выделенной базы `database_name` (обрабатываются только ещё не разобранные товары, повторный прогон данные не перезаписывает), загружает страницу каждого товара и извлекает поля по селекторам профиля: `product_id` (через `product_id_pattern` либо `product_id_attribute`), `product_name`, `product_article`, `product_price`, вкладки «Описание»/«Характеристики»/«Комплектация» (контейнер `product_tabs`, заголовки `product_tabs_nav`, содержимое `product_tabs_content`) и рекомендуемые товары (`recommended_products`). Вкладки сопоставляются с полями по тексту заголовка, содержимое сохраняется как HTML с фолбэком на текст. Данные записываются в колонки таблицы через `shared.site_db.update_product_data`. Между страницами пауза 2 секунды, остановка проверяется между итерациями, одна неудачная страница не прерывает пакет.
- `api/routers/product_page_parser.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-page-parser`), запускает проектный сценарий через `JobManager` и возвращает сводку (обработано/сохранено/с ошибками).
- `templates/dashboard.html` — вкладка «Получение данных со страницы» в карточке «Заполнение описаний LORSHOP» с кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_keywords/`

- `product_keywords.py:run_product_keywords(site_config, worker_count=5, ...)` — универсальный публичный сценарий «Ключевая фраза», не привязанный к сайту. Читает через `shared.site_db.fetch_products_without_keyword` пары `product_id: product_name` товаров со `status_url = 200` и пустым `keyword`, собирает их пачками по 15 штук, подставляет список в `shared/prompts/prompt_change_products_keywords.md` (переменная `{{product_list}}`) и вызывает нейросеть через `chat_completion_with_retries`. Ответ валидируется как HTML-список `<ul class="product_list">…</ul>` (обрезка лишнего до и после, требование хотя бы одного `<li>`), после чего ключевые фразы записываются в колонку `keyword` по `product_id` через `shared.site_db.update_keyword`; чужие `id` из ответа игнорируются. Провайдер и модель берутся из `PRODUCT_KEYWORDS_PROVIDER`/`PRODUCT_KEYWORDS_MODEL` (по умолчанию deepseek / deepseek-v4.1-flash), температура 0.3, максимум токенов 30000. Пачки обрабатываются параллельно (до 5 потоков), запись фраз в базу — последовательно; пауза между запусками пачек 2 секунды.
- `api/routers/product_keywords.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-keywords`), запускает проектный сценарий через `JobManager` и возвращает сводку (товаров/пачек/записано фраз/с ошибками).
- `templates/dashboard.html` — вкладка «Ключевая фраза» в карточке «Заполнение описаний LORSHOP» с выбором потоков, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_serp/`

- `product_serp.py:run_product_serp(site_config, worker_count=5, ...)` — универсальный публичный сценарий «Поиск SERP», не привязанный к сайту. Читает через `shared.site_db.fetch_serp_candidates` товары с непустым `keyword` и пустыми `comp_yandex`/`comp_google`, параллельно (до 10 потоков) собирает URL органической выдачи: до пяти попыток Yandex через `modules.xmlriver.run_module('serp', ...)`, затем Google как резерв один раз. Найденные URL сохраняются JSON-строками в `comp_yandex`/`comp_google` по ключу `url` через `shared.site_db.update_serp_urls`. Порог остановки — 5 × число потоков ошибок подряд.
- `api/routers/product_serp.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-serp`), принимает `worker_count` (1–10), запускает проектный сценарий через `JobManager` и возвращает сводку.
- `templates/dashboard.html` — вкладка «Поиск serp» в карточке «Заполнение описаний LORSHOP» с выбором потоков, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_relevance/`

- `product_relevance.py:run_product_relevance(site_config, worker_count=5, ...)` — универсальный публичный сценарий «Стартовая релевантность», не привязанный к сайту. Читает через `shared.site_db.fetch_relevance_candidates` товары с пустым `important_words`, но с URL в `comp_yandex`/`comp_google`, и параллельно (до 5 потоков) рассчитывает метрики целевой страницы и важные слова конкурентов через `modules.relevance_analyzer.run_analysis`. Общие хелперы `parse_url_list`, `competitors` и `target_metrics` переиспользуются из сценария Vilmed. Результат записывается в `score_before`/`reach_before`/`density_before` и `important_words` по ключу `url` через `shared.site_db.update_relevance_metrics`.
- `api/routers/product_relevance.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-relevance`), принимает `worker_count` (1–5), запускает проектный сценарий через `JobManager` и возвращает сводку.
- `templates/dashboard.html` — вкладка «Стартовая релевантность» в карточке «Заполнение описаний LORSHOP» с выбором потоков, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_words_selection/`

- `product_words_selection.py:run_product_words_selection(site_config, worker_count=5, ...)` — универсальный публичный сценарий «Отбор важных слов», не привязанный к сайту. Читает через `shared.site_db.fetch_words_selection_candidates` товары с непустым `important_words` и пустым `select_imp_words`, подставляет название товара и список слов в `shared/prompts/prompt_select_important_words_3.md` (переменные `{{product_name}}` и `{{words_list}}`) и вызывает нейросеть через `chat_completion_with_retries`. Ответ валидируется как однострочный список через запятую без разметки и длиной не больше исходного списка; результат сохраняется в `select_imp_words` (JSON-массив) по ключу `url` через `shared.site_db.update_selected_words`. Провайдер/модель — `WORDS_SELECTION_PROVIDER`/`WORDS_SELECTION_MODEL` (по умолчанию deepseek / deepseek-v4.1-flash), температура 0.1, токены 32000. Товары обрабатываются параллельно (до 5 потоков), запись результата в базу — последовательно; пауза между запусками товаров 2 секунды.
- `api/routers/product_words_selection.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-words-selection`), запускает проектный сценарий через `JobManager` и возвращает сводку.
- `templates/dashboard.html` — вкладка «Отбор важных слов» в карточке «Заполнение описаний LORSHOP» с выбором потоков, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_description/`

- `product_description.py:run_product_description(site_config, worker_count=5, ...)` — универсальный публичный сценарий «Генерация описания», не привязанный к сайту. Читает через `shared.site_db.fetch_description_candidates` товары со статусом `description_status = 'target'`, непустым `select_imp_words` и пустым `new_description`, подставляет ссылку, название, комплектацию, характеристики, отобранные слова и контактный e-mail в общий промпт `shared/prompts/prompt_for_medical_templates_5k.md` (переменные `{{link}}`, `{{name}}`, `{{configuration}}`, `{{characteristic}}`, `{{words_list}}`, `{{contact_email}}`; e-mail берётся из `site_config['contact_email']`) и вызывает нейросеть через `chat_completion_with_retries`. Ответ валидируется строго: начинается с `<article class="lsd-wrap">` и заканчивается `</article>`; валидный HTML сохраняется в `new_description` по ключу `url` через `shared.site_db.update_description`. Провайдер/модель — `PRODUCT_DESCRIPTION_PROVIDER`/`PRODUCT_DESCRIPTION_MODEL` (по умолчанию deepseek / deepseek-v4.1-flash), температура 0.1, токены 32000. Товары обрабатываются параллельно (до 5 потоков), запись результата в базу — последовательно; пауза между запусками товаров 2 секунды.
- `api/routers/product_description.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-description`), запускает проектный сценарий через `JobManager` и возвращает сводку.
- `templates/dashboard.html` — вкладка «Генерация описания» в карточке «Заполнение описаний LORSHOP» с выбором потоков и настроек нейросети, кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/product_description_insert/`

- `product_description_insert.py:run_product_description_insert(site_config, ...)` — универсальный публичный сценарий «Вставка описания», не привязанный к сайту. Читает через `shared.site_db.fetch_insert_candidates` товары со статусом `description_status = 'target'`, непустым `new_description` и заданным `product_id`, авторизуется в админке один раз (учётные данные передаются параметром `credentials`: `authorization_page`/`login`/`password`, проектные сценарии читают их из окружения) и вставляет готовый HTML в редактор каждого товара по селекторам профиля (`input_login`, `input_password`, `button_login`, `detail_tab`, `html_mode`, `html_textarea`, `save`) и шаблону `template_edit_product_page` с подстановкой `product_id`. После вставки `description_status` меняется на `updated` через `shared.site_db.update_description_status`. Браузер запускается в видимом режиме; в отличие от Vilmed, результат сохранения по селекторам не проверяется — достаточно завершения перехода страницы. Между товарами пауза 1.5 секунды, остановка проверяется между итерациями.
- `api/routers/product_description_insert.py` — HTTP-адаптер с `start`/`stop`/`status`; маршрут параметризован сайтом (`/{site}/product-description-insert`), запускает проектный сценарий через `JobManager` и возвращает сводку (обработано/с ошибками).
- `templates/dashboard.html` — вкладка «Вставка описания» в карточке «Заполнение описаний LORSHOP» с кнопками запуска/остановки, состоянием и прогрессом.

### `scenarios/gnkmed/`

- `gnkmed_product_anons_maker.py:run_gnkmed_product_anons_maker(...)` — проектный сценарий подготовки анонсов для gnkmed.ru; читает профиль `SITE_CONFIGS['gnkmed']` и передаёт его универсальному `run_product_anons_maker` как `site_config`.
- `gnkmed_category_text_maker.py:run_gnkmed_category_text_maker(...)` — проектный сценарий заполнения основного текста для gnkmed.ru; читает профиль `SITE_CONFIGS['gnkmed']` и передаёт его универсальному `run_category_text_maker` как `site_config`.
- `gnkmed_link_manager.py:run_gnkmed_link_manager(urls, action, ...)` — проектный сценарий менеджера ссылок для gnkmed.ru; читает профиль `SITE_CONFIGS['gnkmed']` и передаёт его универсальному `run_link_manager` как `site_config`.
- `gnkmed_link_checker.py:run_gnkmed_link_checker(...)` — проектный сценарий проверки ссылок для gnkmed.ru; читает профиль `SITE_CONFIGS['gnkmed']` и передаёт его универсальному `run_link_checker` как `site_config`.

### `scenarios/riester/`

- `riester_product_anons_maker.py:run_riester_product_anons_maker(...)` — проектный сценарий подготовки анонсов для riester.su; читает профиль `SITE_CONFIGS['riester']` и передаёт его универсальному `run_product_anons_maker` как `site_config`.
- `riester_category_text_maker.py:run_riester_category_text_maker(...)` — проектный сценарий заполнения основного текста для riester.su; читает профиль `SITE_CONFIGS['riester']` и передаёт его универсальному `run_category_text_maker` как `site_config`.
- `riester_link_manager.py:run_riester_link_manager(urls, action, ...)` — проектный сценарий менеджера ссылок для riester.su; читает профиль `SITE_CONFIGS['riester']` и передаёт его универсальному `run_link_manager` как `site_config`.
- `riester_link_checker.py:run_riester_link_checker(...)` — проектный сценарий проверки ссылок для riester.su; читает профиль `SITE_CONFIGS['riester']` и передаёт его универсальному `run_link_checker` как `site_config`.

### `scenarios/canvas_structure/`

- `canvas_structure.py:run_canvas_structure(urls, ...)` — универсальный публичный сценарий построения структуры сайта, не привязанный к конкретному сайту. Для каждой ссылки делает полный скриншот через `modules.site_tools.screenshot`, кодирует его в base64 и вместе с `shared/prompts/prompt_get_breadcrumbs.md` отправляет в vision-модель; ответ валидируется как HTML-список `<ul class="breadcrumbs">…</ul>` с обрезкой лишнего до и после конструкции. Из крошек строятся строки таблицы `Address / H1 / Breadcrumbs` (отсортированные по крошкам) и Obsidian Canvas JSON. Одна неудачная страница не прерывает пакет; остановка проверяется между страницами.
- `api/routers/canvas_structure.py` — HTTP-адаптер с start/stop/status и тремя endpoint скачивания (`/download/canvas-structure/{request_id}/canvas`, `/xlsx` и `/txt`); задача выполняется через общий `JobManager`, прогресс идёт в SSE.
- `templates/dashboard.html` — вкладка «Структура canvas» в карточке «Основные инструменты работы с сайтами» с textarea ссылок, кнопками запуска/остановки и прогрессом.

### `scenarios/category_text_maker/`

- `category_text_maker.py:run_category_text_maker(...)` — универсальный публичный сценарий заполнения основного текста категории, не привязанный к сайту. Принимает необязательный `site_config` (профиль из `SITE_CONFIGS`): если не передан, профиль подбирается по домену. Этапы: загрузка категории и получение `category_name`; анализ релевантности по ключевой фразе (ТОП 20) и отбор слов по пересечению не менее 5, среднему количеству повторений в тексте не менее 1 и нулю повторений на целевой странице; три шага генерации через промпты `prompt_create_main_text_step_1/2/3.md` с валидацией «от маркера начала до маркера конца». Между итерациями пауза 2 секунды, остановка проверяется между этапами.
- `api/routers/category_text_maker.py` — HTTP-адаптер заполнения основного текста; маршрут параметризован сайтом (`/{site}/category-text-maker`), выбирает проектный сценарий по словарю `SITE_RUNNERS` (almamed, lorshop, gnkmed, riester), отдаёт состояние/остановку и формирует TXT.
- `templates/dashboard.html` — вкладка «Основной текст» в карточках ALMAMED, LORSHOP, GNKMED и RIESTER с селектами поисковой системы, региона, провайдера/модели, температуры и токенов.

### `scenarios/vilmed_product_desc/`

- `vilmed_product_desc_check_links.py:run_vilmed_product_desc_check_links(engine, mode, timeout_seconds, attempts, pause_seconds)` — построчно проверяет URL всех записей `vilmed_description_products` или только записей с HTTP-кодом вне 2xx либо `ERROR`; сохраняет числовой HTTP-код в `url_status`, а `ERROR` — когда HTTP-ответ не получен. Параметры по умолчанию берутся из `modules.site_tools.url_status_checker`; отдельная транзакция на строку сохраняет уже выполненные результаты при остановке.
- `vilmed_product_desc_serp.py:run_product_descriptions(engine, worker_count=1)` — выбирает строки `vilmed_description_products` с пустым `description`, непустым `keyword` и обоими `NULL` в `comp_yandex` и `comp_google`; параметр `worker_count` ограничен 1–10, интерфейс по умолчанию предлагает 5 потоков.
- Каждый товар обрабатывается отдельной задачей: до пяти раз вызывает `serp` через `modules.xmlriver.service.run_module`; только если все пять попыток завершились ошибкой или некорректным ответом, один раз вызывает резервный `google_serp`. `shared.parallel_tasks.iter_parallel_tasks` выдаёт следующую строку освободившемуся worker без ожидания остальных; URL сохраняет координатор в управляющем потоке.
- Счётчик ошибок — число подряд завершившихся задач, где оба провайдера не вернули корректный ответ; любой успех сбрасывает его. Порог остановки — `5 × worker_count` двойных отказов подряд (не более 50); после порога новые товары не выдаются, результаты уже активных задач обрабатываются. Ограничение частоты SERP-запросов остаётся внутри каждого товара.
- Общий диспетчер копирует контекст SSE-логирования в workers, поэтому сообщения запросов остаются видны в интерфейсе.
- `vilmed_product_desc_relevance.py:run_product_description_relevance(engine, worker_count=1)` — выбирает строки `vilmed_description_products` с пустыми `description` и `important_words`, где есть SERP-URL. Параметр `worker_count` допускает 1–5; интерфейс предлагает выбрать число потоков, по умолчанию 5.
- Анализ использует `url` и `keyword`, берёт конкурентов из Yandex (при отсутствии пригодных URL — из Google), исключает агрегаторы из `config/config.py` и передаёт `RELEVANCE_EXCLUDED_WORDS` в `modules.relevance_analyzer.run_analysis`. Диспетчер сразу выдаёт новую задачу освободившемуся worker без дополнительной паузы; запись метрик и обновление прогресса сериализованы в управляющем потоке.
- Сценарий релевантности сохраняет метрики целевой страницы в `score_before`, `reach_before`, `density_before`; `important_words` хранится JSON-массивом в текстовом столбце. Слова выбираются по строкам TLP с конкурентным средним не меньше 1 и нулём повторений на целевой странице. При остановке новые задачи не выдаются, а уже активные анализы завершаются и учитываются.
- `vilmed_product_desc_select_words.py:run_vilmed_product_desc_select_words(engine)` — выбирает строки с JSON-массивом `important_words` длиной больше одного элемента и пустым `select_imp_words`; вызывает `modules.openai_api.chat_completion` с temperature `0.1`, max_tokens `10000` и reasoning off. Ответ валидируется как простой список и сохраняется JSON-массивом; на товар выполняется до трёх попыток, между товарами пауза 1 секунда, после пяти последовательных ошибок задача останавливается.
- `vilmed_product_desc_get_html.py:run_vilmed_product_desc_get_html(engine, worker_count=1)` — выбирает строки с непустым `select_imp_words` и `desc_status = 'missing'`; подставляет `url`, `product_name`, `package`, `specifications` и список слов в шаблон `prompt_for_product_vilmed_13k.md`. Если package или specifications отсутствуют, соответствующий заголовок удаляется. `modules.openai_api.chat_completion` вызывается с temperature `0.1`, max_tokens `15000`, reasoning off и таймаутом 120 секунд; ответ принимается только если точно начинается с `<article class="vmd-desc">` и заканчивается `</article>`. На товар выполняются до трёх попыток. Задачи выполняются через `shared.parallel_tasks.iter_parallel_tasks` в 1–5 workers: освободившийся worker получает следующий товар независимо от медленных задач, с собственной паузой по умолчанию 1 секунда; запись БД и обновление прогресса сериализованы в управляющем потоке. После шести последовательных ошибок в порядке завершения новых задач больше не выдаётся, уже активные обрабатываются.
- `vilmed_product_desc_insert_html.py:run_vilmed_product_desc_insert_html(engine)` — выбирает все строки с непустым `html_desc` и `desc_status = 'missing'` без лимита на размер запуска, открывает видимый Chrome через Selenium, вставляет HTML в карточку по `product_id` и обновляет `desc_status` на `inserted` только после подтверждения сохранения.
- `vilmed_product_desc_relevance_after.py:run_product_description_relevance_after(engine, worker_count=1)` — выбирает `inserted`-строки с заполненным `score_before` и пустым `score_after`, берёт конкурентов из `comp_yandex` с fallback на `comp_google`, исключает агрегаторы из `config/config.py` и передаёт `RELEVANCE_EXCLUDED_WORDS` в анализатор. Строки анализируются параллельно (до пяти потоков). После успешного анализа сохраняет `score_after`, `reach_after`, `density_after` и разницу `score_delta = score_after - score_before`; ошибочная строка не останавливает пакет, остановка проверяется между товарами.
- Повторный анализ использует метрики целевой страницы из `modules.relevance_analyzer`: `main_points` → общий балл, `coverage` → охват, `density.density_main_percent` → плотность.
- `vilmed_product_desc_mark_in_table.py:run_vilmed_product_desc_mark_in_table(engine)` — выбирает строки со статусом `inserted` и `mark_in_table = false`, обрабатывает не более пяти за запуск в видимом Chrome, входит в Bitrix и включает `input.titlo-skip` для найденной строки по `product_id`. Флаг `mark_in_table` становится `true` только после того, как в той же строке кнопка `input[value="Сгенерировать"]` получила атрибут `disabled`; между товарами страница обновляется.
- `api/routers/vilmed.py` управляет восемью сценариями через отдельные start/stop/status endpoint и `shared.job_manager.JobManager`; прогресс направляется в панель «Вывод модулей».
- `templates/dashboard.html` содержит вкладки восьми сценариев карточки «Описание товаров vilmed»; первой расположена вкладка «Код URL».
- Сценарии используют существующие поля `score_before`, `reach_before`, `density_before`, `score_after`, `reach_after`, `density_after`, `score_delta`, `select_imp_words`, `html_desc`, `desc_status`, `mark_in_table` и `url_status` без изменения схемы базы данных.
- Тесты Vilmed покрывают сценарии обработки таблицы офлайн, без внешних запросов к сайтам или анализатору.

## Общие компоненты

- `shared/database.py:create_database_engine`, `check_database_connection` — общие SQLAlchemy-инструменты подключения; URL передаётся только из серверного окружения, а движок создаётся и закрывается в lifespan приложения.
- `shared/job_manager.py:JobManager` — потокобезопасное управление независимыми фоновыми задачами: запуск, защита от дублей, статус, счётчики и сигнал остановки; экземпляр создаётся в lifespan приложения.
- `shared/parallel_tasks.py:iter_parallel_tasks` — общий rolling-диспетчер: свободный worker получает следующую задачу, не дожидаясь остальных; результаты возвращаются координатору для сериализованной записи и прогресса. Поддерживает независимый cooldown слотов, остановку новых выдач и копирование контекста логирования.
- `shared/phrase_import.py:parse_phrases` — разбор фраз из текста или XLSX.
- `shared/temp_storage.py:manage_temp_dir` — создание, получение и удаление временных каталогов.
- `shared/log_stream.py:run_with_log_capture`, `stream_session` — захват вывода задачи, передача через SSE и append-сохранение всех сообщений в корневой `logs.txt`; очистка окна интерфейса не очищает архив.
- `shared/link_checker.py:check_link` — проверка доступности ссылки.
- `shared/page_content.py:fetch_page_content` — получение публичной HTML-страницы с ограничением размера/редиректов и извлечение текста через CSS-селекторы.
- `shared/prompt_templates.py:load_prompt_template`, `render_prompt_template` — загрузка Markdown-шаблонов из `shared/prompts/` и проверенная подстановка `{{variables}}`.
- `shared/text_extraction.py:extract_between_markers` — общее извлечение фрагмента между маркерами начала и конца для валидаторов ответов ИИ; лишние символы до и после конструкции отбрасываются.
- `shared/prompts/` — общие текстовые prompt-шаблоны, не содержащие логики исполнения.
- `shared/directory_cleanup.py:clear_directory` — очистка содержимого указанного каталога.

Перед созданием утилиты проверь, действительно ли она нужна нескольким возможностям. Если логика относится только к одной возможности, оставь её в соответствующем пакете `modules/`.

## Поток вызова

1. `main.py` создаёт приложение и подключает `api.routers.router`.
2. `api/routers/__init__.py` собирает отдельные роутеры страниц, системных функций и функциональных пакетов.
3. Роутер проверяет и преобразует HTTP-ввод, затем вызывает публичную Python-функцию функционального пакета или общий сервис.
4. Сценарий напрямую вызывает публичные точки входа модулей и общих утилит, не проходя через FastAPI.
5. Общая инфраструктура из `shared/` подключается по необходимости; она не должна содержать бизнес-логику конкретного сценария или продукта.

Для XMLRiver конкретная цепочка выглядит так: `api/routers/xmlriver.py` → `modules/xmlriver/service.py:run_module` → `modules/xmlriver/registry.py` → функция операции в `modules/xmlriver/` → `modules/xmlriver/export.py`.

Для NEWS-метатегов цепочка выглядит так: `api/routers/auto_news_meta_tags.py` → `scenarios/auto_news_meta_tags.py:run_auto_news_meta_tags` → `shared.page_content` → `shared.prompt_templates` → `modules.openai_api.chat_completion` → ZIP с отдельными TXT-файлами.

Для Vilmed приложение читает `vilmed_reference_categories` в `overspam`; остальные пять листов вручную переносятся командой `python -m modules.vilmed.import_workbook --target-database ИМЯ_БАЗЫ` в независимые таблицы. Все шесть листов хранятся в PostgreSQL, но операции меню и остальные XLSX-сценарии пока продолжают работать с книгой Excel.

## Как добавлять функциональность

### Новый функциональный модуль

1. Создай пакет `modules/<capability>/` с понятным именем.
2. Реализуй основную операцию как публичную Python-функцию с ясными входами, результатом и обработкой ошибок; не импортируй FastAPI в ядро.
3. Если нужен UI/API, добавь или расширь роутер в `api/routers/`. Роутер должен вызвать ту же функцию, доступную сценарию, а не копировать её бизнес-логику.
4. Подключи новый роутер через `api/routers/__init__.py`, если он отдельный.
5. Добавь офлайн-тесты на логику и контракт; внешние сервисы подменяй на границе вызова.

### Новая общая утилита

1. Создавай её в `shared/` только при реальном повторном использовании или явно общей инфраструктурной роли.
2. Сохраняй независимость от FastAPI и от конкретного продуктового сценария.
3. Дай имя, описывающее действие или ответственность, и проверь существующие компоненты на дублирование.

### Новый сценарий

1. Создай сценарий в `scenarios/` как последовательность вызовов публичных функций модулей.
2. Не помещай его orchestration-логику в `shared/` и не вызывай HTTP-маршруты из Python-кода.
3. Добавь тесты, подменяя внешние API и проверяя передачу данных между этапами.
4. Добавляй сценарий в реестр только если реестр реально используется вызывающим кодом; пустой `scenarios/registry.py` сам по себе не является работающим механизмом запуска.

## Проверки и первый запуск PostgreSQL

- Автоматические тесты: `python -m unittest discover -s tests -p 'test*.py'`.
- `tests/run_test.py` — ручной XMLRiver-запуск с внешним API, а не автоматический тест. Не запускать его без явной необходимости и корректной конфигурации окружения.
- После изменения публичных точек входа обновляй эту карту и тесты вместе с кодом.
- Зависимости PostgreSQL добавлены в `requirements.txt`; пароль и полный `DATABASE_URL` хранятся только в окружении процесса/контейнера, не в репозитории. Не публикуй порт PostgreSQL в интернет.
- До миграции вручную проверь, что `DATABASE_URL` указывает на нужную базу. Если приложение запущено в другом контейнере, оба контейнера должны быть в общей Docker-сети; имя хоста `my_db` работает только при наличии такого DNS-алиаса в этой сети.

Для импорта книги Vilmed:

1. Установи зависимости проекта и задай `DATABASE_URL` в окружении приложения.
2. Проверь целевую базу через настроенное подключение; не удаляй и не пересоздавай базу.
3. Выполни `alembic current`, затем `alembic upgrade head`. Миграции добавляют таблицу `vilmed_reference_categories` и пять независимых таблиц для остальных листов.
4. Импортируй справочник командой `python -m modules.vilmed.import_reference --target-database ИМЯ_БАЗЫ`, если он ещё не загружен.
5. Импортируй остальные листы командой `python -m modules.vilmed.import_workbook --target-database ИМЯ_БАЗЫ`. Импортёр проверяет целевую базу, проверяет заголовки книги, вставляет только в пустые таблицы и пропускает уже заполненные.
6. После импорта сверь `COUNT(*)` каждой таблицы с количеством строк данных в соответствующем листе. Для повторной загрузки сначала выясни, почему таблица уже заполнена; автоматического удаления или замены данных нет.

`DATABASE_URL` с PostgreSQL в Docker должен использовать адрес, доступный именно контейнеру приложения, а не DBeaver. Передавай URL только через переменные окружения; приложение не выполняет миграции или импорт автоматически при старте.
