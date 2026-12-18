/**
 * Универсальный контроллер запуска сценария в дашборде.
 *
 * Инкапсулирует единый жизненный цикл вкладки-сценария: подготовка UI,
 * запуск задачи с подпиской на журнал через Server-Sent Events, поллинг
 * состояния, обновление прогресса и статуса, остановку и рендер результата.
 *
 * Вкладка передаёт только конфигурацию (id-префикс, эндпоинты, валидацию,
 * построение payload и рендер результата) — так все блоки выглядят и ведут
 * себя одинаково: кнопки «Запустить»/«Остановить», бейдж состояния,
 * прогресс-бар, журнал и результат.
 *
 * @param {object} config
 * @param {string} config.prefix          id-префикс элементов блока
 * @param {string} config.startUrl        POST-эндпоинт запуска
 * @param {string} config.statusUrl       GET-эндпоинт состояния
 * @param {string} [config.stopUrl]       POST-эндпоинт остановки (нет — без кнопки)
 * @param {string} [config.loaderId]      id индикатора загрузки (опционально)
 * @param {(ctx) => string|null} [config.validate]   вернуть сообщение об ошибке или null
 * @param {(logId: string, action?: string) => FormData} [config.buildPayload]  собрать тело запроса
 * @param {(resultId: string, resultEl: HTMLElement) => Promise<void>} [config.loadResult]
 * @param {(summary: object) => string|null} [config.buildSummary]  текст результата из сводки статуса
 * @param {Array<{buttonId: string, action: string, queuedMessage?: string}>} [config.actions]
 * @param {object} [config.statusFields]  имена полей счётчиков из status-ответа
 * @param {string} [config.queuedMessage]  сообщение при постановке в очередь
 * @param {string} [config.startErrorMessage]
 * @param {string} [config.stopMessage]
 * @param {string} [config.failureMessage]
 * @param {boolean} [config.syncOnInit]   синхронизировать состояние при создании
 */
(function () {
  'use strict';

  const ACTIVE_STATUSES = new Set(['queued', 'running', 'stopping']);
  const LABELS = {
    idle: 'Ожидает запуска',
    queued: 'В очереди',
    running: 'Выполняется',
    stopping: 'Остановка',
    stopped: 'Остановлено',
    completed: 'Завершено',
    failed: 'Ошибка',
  };

  const createLogId = () => {
    const cryptoApi = window.crypto;
    if (typeof cryptoApi?.randomUUID === 'function') return cryptoApi.randomUUID();
    if (typeof cryptoApi?.getRandomValues !== 'function') {
      throw new Error('Браузер не поддерживает генерацию идентификатора запуска.');
    }
    const bytes = cryptoApi.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  };

  const firstValue = (fields, data) => {
    for (const field of fields) {
      const value = Number(data[field]);
      if (!Number.isNaN(value) && value > 0) return value;
    }
    return 0;
  };

  function createRunController(config) {
    const prefix = config.prefix;
    const el = (suffix) => document.getElementById(`${prefix}-${suffix}`);

    const form = el('form');
    const submit = el('submit');
    const startButton = el('start');
    const stop = el('stop');
    const state = el('state') || document.getElementById(`${prefix}-status`);
    const progress = el('progress');
    const progressTrack = el('progress-track');
    const message = el('message');
    const result = el('result');
    const loader = config.loaderId ? document.getElementById(config.loaderId) : null;
    const actionButtons = (config.actions || [])
        .map((item) => ({ ...item, element: document.getElementById(item.buttonId) }))
        .filter((item) => item.element);
    const setTriggerButtonsDisabled = (disabled) => {
        if (submit) submit.disabled = disabled;
        if (startButton) startButton.disabled = disabled;
        actionButtons.forEach((item) => { item.element.disabled = disabled; });
    };

    const getLogOutput = () => document.getElementById('live-log-output');
    const getLogStatus = () => document.getElementById('live-log-status');

    const statusFields = config.statusFields || {};
    const totalFields = statusFields.total || ['candidate_count', 'total_count'];
    const processedFields = statusFields.processed || ['processed_count'];
    const errorFields = statusFields.error || ['error_count'];

    let pollTimer = null;
    let logStream = null;
    let loadedResultId = null;
    let currentStatus = 'idle';

    const showError = (text) => {
      const alert = document.createElement('div');
      alert.className = 'alert alert-danger';
      alert.textContent = text;
      result.replaceChildren(alert);
    };

    const renderStatus = (data) => {
      currentStatus = data.status || 'idle';
      const active = ACTIVE_STATUSES.has(data.status);
      const total = firstValue(totalFields, data);
      const processed = firstValue(processedFields, data);
      const errors = firstValue(errorFields, data);
      const percent = total ? Math.min(100, Math.round(processed * 100 / total)) : 0;
      setTriggerButtonsDisabled(active);
      if (loader) loader.hidden = !active;
      if (stop) stop.disabled = data.status !== 'running';
      state.textContent = LABELS[data.status] || data.status;
      state.className = `badge ${data.status === 'failed' ? 'text-bg-danger' : active ? 'text-bg-primary' : 'text-bg-secondary'}`;
      progress.style.width = `${percent}%`;
      progressTrack.setAttribute('aria-valuenow', String(percent));
      if (config.showCounters === false) {
        message.textContent = data.message || '';
      } else {
        message.textContent = `${data.message || ''} · ${processed}/${total}; ошибок: ${errors}`;
      }
      if (typeof config.onStatusChange === 'function') config.onStatusChange(data, { active });
    };

    const refresh = async () => {
      const response = await fetch(config.statusUrl);
      if (!response.ok) throw new Error('Не удалось получить состояние задачи.');
      const data = await response.json();
      renderStatus(data);
      if (!ACTIVE_STATUSES.has(data.status)) {
        if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
        if (data.status === 'completed') {
          if (typeof config.loadResult === 'function') {
            try { await config.loadResult(data.result_id, result); }
            catch (error) { showError(error.message); }
          } else if (typeof config.buildSummary === 'function') {
            const text = config.buildSummary(data.summary);
            if (text) {
              const alert = document.createElement('div');
              alert.className = 'alert alert-success';
              alert.setAttribute('role', 'alert');
              alert.textContent = text;
              result.replaceChildren(alert);
            }
          }
        } else if (data.status === 'failed') {
          showError(data.message || config.failureMessage || 'Сценарий завершился с ошибкой.');
        }
      }
    };

    const prepare = () => {
      setTriggerButtonsDisabled(false);
      if (loader) loader.hidden = true;
      if (stop) stop.disabled = true;
      result.replaceChildren();
      progress.style.width = '0%';
      progressTrack.setAttribute('aria-valuenow', '0');
      state.textContent = LABELS.idle;
      state.className = 'badge text-bg-secondary';
      message.textContent = '';
    };

    const start = async (action, queuedMessage) => {
      const validationError = config.validate ? config.validate({ form, get: el }) : null;
      if (validationError) { showError(validationError); return; }

      const logOutput = getLogOutput();
      const logStatus = getLogStatus();
      if (!logOutput || !logStatus) { showError('Не найдена панель вывода журнала.'); return; }

      setTriggerButtonsDisabled(true);
      if (loader) loader.hidden = false;
      if (stop) stop.disabled = true;
      result.replaceChildren();
      progress.style.width = '0%';
      progressTrack.setAttribute('aria-valuenow', '0');
      state.textContent = LABELS.queued;
      state.className = 'badge text-bg-primary';
      message.textContent = queuedMessage || config.queuedMessage || 'Запуск…';
      logOutput.textContent = '';

      try {
        const logId = createLogId();
        if (logStream) logStream.close();
        logStatus.textContent = 'подключение…';
        logStream = new EventSource(`/logs/${logId}`);
        logStream.onopen = () => { logStatus.textContent = 'выполняется'; };
        logStream.onmessage = (event) => window.appendLiveLogChunk(logOutput, JSON.parse(event.data));
        logStream.addEventListener('done', () => {
          logStatus.textContent = 'завершено';
          logStream.close();
          logStream = null;
        });
        logStream.onerror = () => { logStatus.textContent = 'переподключение…'; };

        const payload = config.buildPayload ? config.buildPayload(logId, action) : new FormData(form);
        if (!payload.has('log_id')) payload.set('log_id', logId);
        const fetchOptions = { method: 'POST', body: payload };
        if (config.startupTimeoutMs) {
          const controller = new AbortController();
          const timeoutId = window.setTimeout(() => controller.abort(), config.startupTimeoutMs);
          fetchOptions.signal = controller.signal;
          try {
            const response = await fetch(config.startUrl, fetchOptions);
            window.clearTimeout(timeoutId);
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || 'Не удалось запустить сценарий.');
            loadedResultId = null;
            renderStatus(data);
            if (pollTimer) clearInterval(pollTimer);
            pollTimer = setInterval(() => refresh().catch((error) => showError(error.message)), 1000);
            await refresh().catch((error) => showError(error.message));
          } finally {
            window.clearTimeout(timeoutId);
          }
          return;
        }
        const response = await fetch(config.startUrl, fetchOptions);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Не удалось запустить сценарий.');
        loadedResultId = null;
        renderStatus(data);
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(() => refresh().catch((error) => showError(error.message)), 1000);
        await refresh().catch((error) => showError(error.message));
      } catch (error) {
        if (config.recoverOnError) {
          try { await refresh(); } catch { /* сервер пока недоступен */ }
          if (ACTIVE_STATUSES.has(currentStatus)) {
            message.textContent = 'Задача выполняется; состояние восстановлено с сервера.';
            if (pollTimer) clearInterval(pollTimer);
            pollTimer = setInterval(() => refresh().catch((e) => showError(e.message)), 1000);
            return;
          }
        }
        if (logStream) { logStream.close(); logStream = null; }
        logStatus.textContent = 'ошибка';
        setTriggerButtonsDisabled(false);
        if (loader) loader.hidden = true;
        if (stop) stop.disabled = true;
        state.textContent = LABELS.failed;
        state.className = 'badge text-bg-danger';
        showError(error.name === 'AbortError'
            ? 'Сервер не подтвердил запуск за 15 секунд. Состояние задачи проверено.'
            : error.message || config.startErrorMessage || 'Не удалось выполнить сценарий.');
      }
    };

    const requestStop = async () => {
      if (stop) stop.disabled = true;
      state.textContent = LABELS.stopping;
      state.className = 'badge text-bg-primary';
      message.textContent = config.stopMessage || 'Передан запрос на остановку.';
      try {
        const response = await fetch(config.stopUrl, { method: 'POST' });
        const data = await response.json();
        renderStatus(data);
        if (ACTIVE_STATUSES.has(data.status)) {
          if (!pollTimer) {
            pollTimer = setInterval(
              () => refresh().catch((error) => showError(error.message)),
              1000,
            );
          }
          await refresh().catch((error) => showError(error.message));
        }
      } catch (error) {
        showError('Не удалось отправить запрос на остановку.');
      }
    };

    if (actionButtons.length) {
      actionButtons.forEach((item) => {
        item.element.addEventListener('click', () => {
          prepare();
          start(item.action, item.queuedMessage);
        });
      });
    } else {
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        prepare();
        start();
      });
      if (startButton) {
        startButton.addEventListener('click', () => {
          prepare();
          start();
        });
      }
    }
    if (stop && config.stopUrl) stop.addEventListener('click', requestStop);

    prepare();
    if (config.syncOnInit !== false) {
      refresh().catch(() => { /* статус станет виден при первом запуске */ });
    }

    return { prepare, start, refresh, requestStop, renderStatus };
  }

  window.createRunController = createRunController;
})();
