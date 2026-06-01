<script setup>
import { ref, reactive, onUnmounted, onMounted, nextTick, computed, watch } from 'vue'

// ─── Конфигурация ───
const API_URL = 'http://127.0.0.1:8000/api/v1/report'
const HEARTBEAT_URL = 'http://127.0.0.1:8000/api/v1/heartbeat'
const HEARTBEAT_INTERVAL = 60000  // 60 секунд

// ─── Состояние ───
const documents = ref([])
const logs = ref([])
const isAutopilot = ref(false)
const autopilotTimer = ref(null)
const docCounter = ref(1)

// ─── Heartbeat (активный мониторинг) ───
const SERVICES = [
  { name: 'doc-service', label: '📄 Документы', description: 'Создание документов' },
  { name: 'validation-service', label: '✅ Валидация', description: 'Проверка данных' },
  { name: 'signing-service', label: '🖋️ Подписание', description: 'ЭЦП подписи' },
  { name: 'routing-service', label: '🔀 Маршрутизация', description: 'Отправка в ЭДО' },
  { name: 'archive-service', label: '📦 Архивация', description: 'Долгосрочное хранение' },
]

// Состояние каждого сервиса: true = отправляет heartbeat
const serviceStates = reactive(
  Object.fromEntries(SERVICES.map(s => [s.name, true]))
)
const heartbeatTimers = ref({})
const isHeartbeatActive = ref(false)

// ─── Тема ───
const isDark = ref(true)

function applyTheme(dark) {
  document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light')
  localStorage.setItem('theme', dark ? 'dark' : 'light')
}

function toggleTheme() {
  isDark.value = !isDark.value
  applyTheme(isDark.value)
}

onMounted(() => {
  const saved = localStorage.getItem('theme')
  if (saved) {
    isDark.value = saved === 'dark'
  } else {
    isDark.value = !window.matchMedia('(prefers-color-scheme: light)').matches
  }
  applyTheme(isDark.value)
})

// ─── Форма создания документа ───
const form = reactive({
  type: 'Договор',
  number: '',
  counterparty: '',
  amount: ''
})

const docTypes = ['Договор', 'Акт', 'Счёт', 'Накладная', 'Приказ', 'Счёт-фактура']
const counterparties = ['ООО "Альфа"', 'ЗАО "Бета"', 'ИП Иванов', 'ООО "ТехноСервис"', 'АО "Логистика"', 'ООО "СтройМонтаж"']

// ─── Лог ───
function log(message, type = 'info') {
  logs.value.unshift({
    id: Date.now() + Math.random(),
    time: new Date().toLocaleTimeString(),
    message,
    type
  })
  if (logs.value.length > 100) logs.value.length = 100
}

// ─── Отправка ошибки в API мониторинга ───
async function sendErrorReport(message, stackTrace, context) {
  const payload = { message, stacktrace: stackTrace, context }
  try {
    const res = await fetch(API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-API-Key': 'default-key' },
      body: JSON.stringify(payload)
    })
    if (res.status === 202) {
      log(`[MONITORING] Ошибка отправлена в систему мониторинга`, 'warning')
    } else {
      log(`[MONITORING] Ошибка отправки: ${res.status}`, 'error')
    }
  } catch (err) {
    log(`[MONITORING] Сеть недоступна: ${err.message}`, 'error')
  }
}

// ─── 5-этапная обработка документа ───
// Утилита: случайный элемент из массива
function pick(arr) { return arr[Math.floor(Math.random() * arr.length)] }

const STAGES = [
  { key: 'creation', label: 'Создание', icon: '📄', errorRate: 0.20,
    makeError: (doc) => pick([
      { type: 'TypeError',  errorType: 'logical',
        msg: `Недопустимый формат данных для ${doc.type} №${doc.number}`,
        traceMsg: 'Недопустимый формат данных для документа', variant: 0 },
      { type: 'SchemaError', errorType: 'logical',
        msg: `Документ ${doc.type} №${doc.number} не соответствует XML-схеме v2.1`,
        traceMsg: 'Документ не соответствует XML-схеме', variant: 1 },
      { type: 'EncodingError', errorType: 'technical',
        msg: `Недопустимая кодировка символа '\\xef' в поле "Контрагент" документа ${doc.type} №${doc.number}`,
        traceMsg: 'Недопустимая кодировка символа в текстовом поле документа', variant: 2 },
    ]) },

  { key: 'validation', label: 'Валидация', icon: '✅', errorRate: 0.30,
    makeError: (doc) => pick([
      { type: 'ValueError', errorType: 'logical',
        msg: `Отсутствует обязательное поле "amount" для ${doc.type} №${doc.number}`,
        traceMsg: 'Отсутствует обязательное поле для валидации документа', variant: 0 },
      { type: 'ValidationError', errorType: 'logical',
        msg: `Некорректная структура ИНН контрагента "${doc.counterparty}": не совпадает контрольная сумма`,
        traceMsg: 'Некорректная структура ИНН: не совпадает контрольная сумма', variant: 1 },
      { type: 'BusinessRuleError', errorType: 'logical',
        msg: `Сумма ${doc.amount} ₽ в ${doc.type} №${doc.number} превышает допустимый лимит (500 000 ₽)`,
        traceMsg: 'Сумма документа превышает допустимый лимит', variant: 2 },
      { type: 'DuplicateError', errorType: 'logical',
        msg: `Обнаружен дубликат: ${doc.type} №${doc.number} уже зарегистрирован в реестре`,
        traceMsg: 'Обнаружен дубликат документа в реестре', variant: 3 },
    ]) },

  { key: 'signing', label: 'Подписание ЭЦП', icon: '🖋️', errorRate: 0.15,
    makeError: (doc) => {
      const s = pick(['simple_eds', 'basic_eds', 'legacy_eds'])
      return pick([
        { type: 'ValueError', errorType: 'logical',
          msg: `Неверный тип подписи для ${doc.type}: ожидается 'qualified_eds', получен '${s}'`,
          traceMsg: "Неверный тип подписи: ожидается 'qualified_eds'", variant: 0 },
        { type: 'CertificateExpiredError', errorType: 'technical',
          msg: `Сертификат ЭЦП истёк 2026-03-15. Подписание ${doc.type} №${doc.number} невозможно`,
          traceMsg: 'Сертификат ЭЦП истёк, подписание невозможно', variant: 1 },
        { type: 'CryptoProviderError', errorType: 'technical',
          msg: `КриптоПро CSP не отвечает (pid=4821). Подписание ${doc.type} №${doc.number} прервано`,
          traceMsg: 'КриптоПро CSP не отвечает, подписание прервано', variant: 2 },
        { type: 'SignatureError', errorType: 'logical',
          msg: `Несовпадение хеша подписи для ${doc.type} №${doc.number}: документ был изменён после создания`,
          traceMsg: 'Несовпадение хеша подписи: документ был изменён после создания', variant: 3 },
      ])
    } },

  { key: 'routing', label: 'Маршрутизация', icon: '🔀', errorRate: 0.25,
    makeError: (doc) => {
      const p = pick(['СМЭВ', 'Диадок', 'СБИС', 'Контур.ЭДО'])
      return pick([
        { type: 'ConnectionError', errorType: 'integration',
          msg: `Провайдер ${p} не ответил (timeout=30s). Документ '${doc.type}' не доставлен.`,
          traceMsg: 'ЭДО-провайдер не ответил за отведённое время (timeout=30s)', variant: 0 },
        { type: 'HTTPError', errorType: 'integration',
          msg: `${p} вернул HTTP 502 Bad Gateway при отправке ${doc.type} №${doc.number}`,
          traceMsg: 'ЭДО-провайдер вернул HTTP 502 Bad Gateway', variant: 1 },
        { type: 'AuthenticationError', errorType: 'integration',
          msg: `Токен доступа к ${p} истёк. Маршрутизация ${doc.type} №${doc.number} отклонена`,
          traceMsg: 'Токен доступа к ЭДО-провайдеру истёк', variant: 2 },
        { type: 'ProtocolError', errorType: 'integration',
          msg: `Некорректный SOAP-ответ от ${p}: отсутствует элемент <MessageId>`,
          traceMsg: 'Некорректный SOAP-ответ от ЭДО-провайдера', variant: 3 },
      ])
    } },

  { key: 'archiving', label: 'Архивация', icon: '📦', errorRate: 0.20,
    makeError: (doc) => {
      const b = pick(['PostgreSQL Archive DB', 'S3 (MinIO)', 'NAS хранилище'])
      return pick([
        { type: 'IOError', errorType: 'technical',
          msg: `Ошибка записи в ${b} (код: ENOSPC). Документ '${doc.type}' не архивирован.`,
          traceMsg: 'Ошибка записи в архивное хранилище (ENOSPC)', variant: 0 },
        { type: 'ConnectionResetError', errorType: 'technical',
          msg: `Соединение с ${b} сброшено (ECONNRESET). Архивация ${doc.type} №${doc.number} прервана`,
          traceMsg: 'Соединение с архивным хранилищем сброшено (ECONNRESET)', variant: 1 },
        { type: 'TimeoutError', errorType: 'technical',
          msg: `Таймаут при записи в ${b} (>60s). Документ ${doc.type} №${doc.number} не сохранён`,
          traceMsg: 'Таймаут при записи в архивное хранилище', variant: 2 },
      ])
    } }
]

// Фиксированные номера строк для каждого варианта ошибки на каждом этапе.
// Уникальные строки гарантируют уникальный fingerprint (SHA-256) для каждого типа сбоя.
const STAGE_LINES = {
  creation:   [
    { handler: 42,  pipeline: 15, stage: 78 },
    { handler: 42,  pipeline: 15, stage: 83 },
    { handler: 42,  pipeline: 15, stage: 89 },
  ],
  validation: [
    { handler: 67,  pipeline: 23, stage: 112 },
    { handler: 67,  pipeline: 23, stage: 118 },
    { handler: 67,  pipeline: 23, stage: 124 },
    { handler: 67,  pipeline: 23, stage: 130 },
  ],
  signing: [
    { handler: 91,  pipeline: 31, stage: 145 },
    { handler: 91,  pipeline: 31, stage: 152 },
    { handler: 91,  pipeline: 31, stage: 158 },
    { handler: 91,  pipeline: 31, stage: 164 },
  ],
  routing: [
    { handler: 118, pipeline: 38, stage: 173 },
    { handler: 118, pipeline: 38, stage: 179 },
    { handler: 118, pipeline: 38, stage: 185 },
    { handler: 118, pipeline: 38, stage: 191 },
  ],
  archiving: [
    { handler: 143, pipeline: 45, stage: 201 },
    { handler: 143, pipeline: 45, stage: 207 },
    { handler: 143, pipeline: 45, stage: 213 },
  ],
}

function generateStackTrace(errorType, errorMsg, stageKey, variant = 0) {
  const stageArr = STAGE_LINES[stageKey] || STAGE_LINES.creation
  const lines = stageArr[variant] || stageArr[0]
  return `Traceback (most recent call last):
  File "document_service.py", line ${lines.handler}, in process_document
    result = handler.execute(document)
  File "pipeline.py", line ${lines.pipeline}, in execute
    stage_result = self._run_stage(context)
  File "stages/${stageKey}.py", line ${lines.stage}, in _run_stage
    raise ${errorType}("${errorMsg}")
${errorType}: ${errorMsg}`
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function processDocument(doc) {
  for (let i = 0; i < STAGES.length; i++) {
    const stage = STAGES[i]

    // Обновить текущий этап
    doc.currentStage = i
    doc.stageLabel = stage.label
    doc.status = 'processing'

    log(`[${stage.icon}] ${stage.label}: ${doc.type} №${doc.number}`, 'info')

    await sleep(600 + Math.random() * 900)

    // Проверка ошибки
    if (Math.random() < stage.errorRate) {
      const { type, msg, traceMsg, errorType, variant } = stage.makeError(doc)
      const stack = generateStackTrace(type, traceMsg || msg, stage.key, variant)

      doc.status = 'error'
      doc.errorStage = stage.label
      doc.errorMessage = msg

      log(`[❌] ОШИБКА на этапе "${stage.label}": ${msg}`, 'error')

      sendErrorReport(msg, stack, {
        stage: stage.key,
        doc_type: doc.type,
        doc_number: doc.number,
        counterparty: doc.counterparty,
        error_type: errorType
      })

      return
    }

    doc.completedStages = i + 1
  }

  doc.status = 'completed'
  doc.stageLabel = 'Завершён'
  log(`[🎉] Документ ${doc.type} №${doc.number} успешно обработан`, 'success')
}

// ─── Создание документа ───
function createDocument(overrides = null) {
  const num = overrides?.number || form.number || `ДОК-${String(docCounter.value).padStart(4, '0')}`
  const doc = reactive({
    id: Date.now() + Math.random(),
    type: overrides?.type || form.type,
    number: num,
    counterparty: overrides?.counterparty || form.counterparty || counterparties[Math.floor(Math.random() * counterparties.length)],
    amount: overrides?.amount || form.amount || (Math.floor(Math.random() * 500000) + 10000),
    status: 'pending',
    currentStage: -1,
    completedStages: 0,
    stageLabel: 'В очереди',
    errorStage: null,
    errorMessage: null,
    createdAt: new Date().toLocaleTimeString()
  })

  docCounter.value++
  documents.value.unshift(doc)
  log(`[📄] Создан документ: ${doc.type} №${doc.number} (${doc.counterparty})`, 'info')

  processDocument(doc)

  // Сброс формы
  if (!overrides) {
    form.number = ''
    form.amount = ''
  }
}

// ─── Автопилот ───
function toggleAutopilot() {
  isAutopilot.value = !isAutopilot.value

  if (isAutopilot.value) {
    log('[🤖] Автопилот ВКЛЮЧЁН — создание документов каждые 3-5 сек', 'warning')
    runAutopilot()
  } else {
    log('[🤖] Автопилот ВЫКЛЮЧЕН', 'info')
    clearTimeout(autopilotTimer.value)
  }
}

function runAutopilot() {
  if (!isAutopilot.value) return

  const type = docTypes[Math.floor(Math.random() * docTypes.length)]
  const cp = counterparties[Math.floor(Math.random() * counterparties.length)]
  const num = `AUTO-${String(docCounter.value).padStart(4, '0')}`
  const amt = Math.floor(Math.random() * 500000) + 5000

  createDocument({ type, number: num, counterparty: cp, amount: amt })

  const delay = 3000 + Math.random() * 2000
  autopilotTimer.value = setTimeout(runAutopilot, delay)
}

onUnmounted(() => {
  clearTimeout(autopilotTimer.value)
  stopAllHeartbeats()
})

// ─── Heartbeat логика ───
async function sendHeartbeat(serviceName) {
  try {
    const res = await fetch(HEARTBEAT_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-API-Key': 'default-key' },
      body: JSON.stringify({
        service_name: serviceName,
        metadata: { uptime: Math.floor(Math.random() * 86400), version: '1.2.0' }
      })
    })
    if (res.ok) {
      log(`[💓] Heartbeat отправлен: ${serviceName}`, 'info')
    } else {
      log(`[💓] Heartbeat ошибка ${res.status}: ${serviceName}`, 'error')
    }
  } catch (err) {
    log(`[💓] Heartbeat недоступен: ${serviceName} — ${err.message}`, 'error')
  }
}

function startServiceHeartbeat(serviceName) {
  // Сразу отправить первый heartbeat
  sendHeartbeat(serviceName)
  // Затем каждые HEARTBEAT_INTERVAL
  heartbeatTimers.value[serviceName] = setInterval(() => {
    if (serviceStates[serviceName]) {
      sendHeartbeat(serviceName)
    }
  }, HEARTBEAT_INTERVAL)
}

function stopServiceHeartbeat(serviceName) {
  if (heartbeatTimers.value[serviceName]) {
    clearInterval(heartbeatTimers.value[serviceName])
    delete heartbeatTimers.value[serviceName]
  }
}

function toggleService(serviceName) {
  serviceStates[serviceName] = !serviceStates[serviceName]
  if (serviceStates[serviceName]) {
    log(`[🟢] Сервис ${serviceName} ЗАПУЩЕН — heartbeat возобновлён`, 'success')
    startServiceHeartbeat(serviceName)
  } else {
    log(`[🔴] Сервис ${serviceName} ОСТАНОВЛЕН — имитация падения`, 'error')
    stopServiceHeartbeat(serviceName)
  }
}

function startAllHeartbeats() {
  isHeartbeatActive.value = true
  log('[💓] Heartbeat ВКЛЮЧЁН для всех сервисов (интервал: 60 сек)', 'warning')
  for (const svc of SERVICES) {
    if (serviceStates[svc.name]) {
      startServiceHeartbeat(svc.name)
    }
  }
}

function stopAllHeartbeats() {
  isHeartbeatActive.value = false
  for (const svc of SERVICES) {
    stopServiceHeartbeat(svc.name)
  }
  log('[💓] Heartbeat ВЫКЛЮЧЕН для всех сервисов', 'info')
}

function toggleHeartbeat() {
  if (isHeartbeatActive.value) {
    stopAllHeartbeats()
  } else {
    startAllHeartbeats()
  }
}

// ─── Вычисляемые ───
const stats = computed(() => {
  const total = documents.value.length
  const completed = documents.value.filter(d => d.status === 'completed').length
  const errors = documents.value.filter(d => d.status === 'error').length
  const processing = documents.value.filter(d => d.status === 'processing' || d.status === 'pending').length
  return { total, completed, errors, processing }
})

function formatAmount(val) {
  return Number(val).toLocaleString('ru-RU') + ' ₽'
}
</script>

<template>
  <div class="app-layout" :data-theme="isDark ? 'dark' : 'light'">
    <!-- ─── Шапка ─── -->
    <header class="app-header">
      <div class="header-left">
        <span class="header-icon">📄</span>
        <div>
          <h1>Система документооборота</h1>
          <p class="header-sub">Демо-приложение — обработка документов с 5-этапным пайплайном</p>
        </div>
      </div>
      <div class="header-right">
        <div class="mini-stats">
          <span class="mini-stat">📊 {{ stats.total }}</span>
          <span class="mini-stat success">✅ {{ stats.completed }}</span>
          <span class="mini-stat danger">❌ {{ stats.errors }}</span>
          <span class="mini-stat info">⏳ {{ stats.processing }}</span>
        </div>
        <button
          class="autopilot-btn"
          :class="{ active: isAutopilot }"
          @click="toggleAutopilot"
        >
          <span class="autopilot-dot" :class="{ pulsing: isAutopilot }"></span>
          {{ isAutopilot ? 'Остановить автопилот' : '🤖 Автопилот' }}
        </button>
        <button class="theme-toggle" @click="toggleTheme" :title="isDark ? 'Светлая тема' : 'Тёмная тема'" id="themeToggleBtn">
          <span class="theme-icon" :class="{ 'is-light': !isDark }">{{ isDark ? '🌙' : '☀️' }}</span>
        </button>
      </div>
    </header>

    <div class="app-body">
      <!-- ─── Боковая панель: форма создания ─── -->
      <aside class="sidebar">
        <div class="sidebar-card">
          <h3>📝 Новый документ</h3>
          <div class="form-group">
            <label>Тип документа</label>
            <select v-model="form.type" id="docTypeSelect">
              <option v-for="t in docTypes" :key="t" :value="t">{{ t }}</option>
            </select>
          </div>
          <div class="form-group">
            <label>Номер</label>
            <input
              v-model="form.number"
              type="text"
              :placeholder="`ДОК-${String(docCounter).padStart(4, '0')}`"
              id="docNumberInput"
            />
          </div>
          <div class="form-group">
            <label>Контрагент</label>
            <select v-model="form.counterparty" id="counterpartySelect">
              <option value="">Случайный</option>
              <option v-for="c in counterparties" :key="c" :value="c">{{ c }}</option>
            </select>
          </div>
          <div class="form-group">
            <label>Сумма, ₽</label>
            <input
              v-model="form.amount"
              type="number"
              placeholder="Случайная"
              id="docAmountInput"
            />
          </div>
          <button class="create-btn" @click="createDocument()" id="createDocBtn">
            ➕ Создать документ
          </button>
        </div>

        <!-- Легенда этапов -->
        <div class="sidebar-card legend-card">
          <h3>📋 Этапы обработки</h3>
          <div class="legend-items">
            <div class="legend-item" v-for="s in STAGES" :key="s.key">
              <span class="legend-icon">{{ s.icon }}</span>
              <span class="legend-label">{{ s.label }}</span>
              <span class="legend-rate">{{ Math.round(s.errorRate * 100) }}% ошибок</span>
            </div>
          </div>
        </div>

        <!-- Heartbeat панель -->
        <div class="sidebar-card heartbeat-card">
          <div class="heartbeat-header">
            <h3>💓 Heartbeat</h3>
            <button
              class="heartbeat-toggle"
              :class="{ active: isHeartbeatActive }"
              @click="toggleHeartbeat"
            >
              {{ isHeartbeatActive ? '⏹ Стоп' : '▶ Старт' }}
            </button>
          </div>
          <p class="heartbeat-desc">Имитация пинга микросервисов каждые 60 сек</p>
          <div class="services-list">
            <div
              v-for="svc in SERVICES"
              :key="svc.name"
              class="svc-item"
              :class="{ offline: !serviceStates[svc.name] }"
            >
              <div class="svc-indicator" :class="serviceStates[svc.name] ? 'online' : 'offline'"></div>
              <div class="svc-info">
                <span class="svc-label">{{ svc.label }}</span>
                <span class="svc-name">{{ svc.name }}</span>
              </div>
              <button
                class="svc-toggle-btn"
                :class="serviceStates[svc.name] ? 'btn-stop' : 'btn-start'"
                @click="toggleService(svc.name)"
                :disabled="!isHeartbeatActive"
                :title="serviceStates[svc.name] ? 'Остановить (имитация падения)' : 'Запустить'"
              >
                {{ serviceStates[svc.name] ? '⏹' : '▶' }}
              </button>
            </div>
          </div>
        </div>
      </aside>

      <!-- ─── Основная область ─── -->
      <main class="main-content">
        <!-- Журнал документов -->
        <div class="documents-panel">
          <div class="panel-header">
            <h2>📑 Журнал документов</h2>
            <span class="panel-count">{{ documents.length }}</span>
          </div>

          <div class="documents-list" v-if="documents.length > 0">
            <div
              v-for="doc in documents"
              :key="doc.id"
              class="doc-card"
              :class="{ 'doc-error': doc.status === 'error', 'doc-done': doc.status === 'completed', 'doc-processing': doc.status === 'processing' || doc.status === 'pending' }"
            >
              <div class="doc-main">
                <div class="doc-info">
                  <span class="doc-type">{{ doc.type }}</span>
                  <span class="doc-number">№ {{ doc.number }}</span>
                  <span class="doc-cp">{{ doc.counterparty }}</span>
                </div>
                <div class="doc-amount">{{ formatAmount(doc.amount) }}</div>
              </div>

              <!-- Pipeline визуализация -->
              <div class="doc-pipeline">
                <div
                  v-for="(stage, idx) in STAGES"
                  :key="stage.key"
                  class="pipeline-step"
                  :class="{
                    'step-done': idx < doc.completedStages,
                    'step-active': idx === doc.currentStage && doc.status === 'processing',
                    'step-error': doc.status === 'error' && idx === doc.currentStage,
                    'step-pending': idx > doc.currentStage
                  }"
                >
                  <span class="step-icon">{{ stage.icon }}</span>
                  <span class="step-label">{{ stage.label }}</span>
                </div>
              </div>

              <!-- Ошибка (если есть) -->
              <div class="doc-error-msg" v-if="doc.status === 'error'">
                ❌ {{ doc.errorStage }}: {{ doc.errorMessage }}
              </div>

              <div class="doc-footer">
                <span class="doc-time">{{ doc.createdAt }}</span>
                <span class="doc-status-label" :class="'status-' + doc.status">
                  {{ doc.status === 'completed' ? '✅ Обработан' : doc.status === 'error' ? '❌ Ошибка' : doc.status === 'processing' ? '⏳ ' + doc.stageLabel : '⏳ В очереди' }}
                </span>
              </div>
            </div>
          </div>

          <div class="empty-documents" v-else>
            <div class="empty-icon">📋</div>
            <p>Документов пока нет</p>
            <p class="empty-hint">Создайте документ вручную или запустите автопилот</p>
          </div>
        </div>

        <!-- Лог событий -->
        <div class="log-panel">
          <div class="log-header">
            <div class="log-dots">
              <span class="dot dot-red"></span>
              <span class="dot dot-yellow"></span>
              <span class="dot dot-green"></span>
            </div>
            <span class="log-title">Системные логи</span>
            <button class="log-clear" @click="logs = []" v-if="logs.length">Очистить</button>
          </div>
          <div class="log-body">
            <div v-for="entry in logs" :key="entry.id" class="log-entry" :class="'log-' + entry.type">
              <span class="log-time">[{{ entry.time }}]</span>
              <span class="log-msg">{{ entry.message }}</span>
            </div>
            <div v-if="logs.length === 0" class="log-empty">Ожидание действий пользователя...</div>
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
/* ─── Layout ─── */
.app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-body);
  color: var(--text-primary);
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  transition: background 0.3s ease, color 0.3s ease;
}

.app-header {
  background: var(--header-bg);
  padding: 1rem 2rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 4px 24px var(--header-shadow);
  gap: 1rem;
  flex-wrap: wrap;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.header-icon { font-size: 2rem; }

.header-left h1 {
  font-size: 1.3rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 0;
  color: #fff;
}

.header-sub {
  font-size: 0.8rem;
  color: var(--header-sub);
  margin: 0;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 1rem;
}

.mini-stats {
  display: flex;
  gap: 0.75rem;
  font-size: 0.85rem;
  font-weight: 600;
}

.mini-stat { color: var(--header-stat); }
.mini-stat.success { color: #4ade80; }
.mini-stat.danger { color: #f87171; }
.mini-stat.info { color: #60a5fa; }

.autopilot-btn {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  background: var(--btn-autopilot-bg);
  border: 1px solid var(--btn-autopilot-border);
  color: #fff;
  padding: 0.55rem 1.1rem;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.2s;
}

.autopilot-btn:hover { background: var(--btn-autopilot-hover); }
.autopilot-btn.active { background: #dc2626; border-color: #dc2626; }

.autopilot-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--btn-autopilot-dot);
}

.autopilot-dot.pulsing {
  background: #fbbf24;
  animation: pulse 1s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.5; transform: scale(0.7); }
}

/* ─── Theme toggle ─── */
.theme-toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: var(--btn-autopilot-bg);
  border: 1px solid var(--btn-autopilot-border);
  cursor: pointer;
  transition: all 0.25s ease;
  padding: 0;
}

.theme-toggle:hover {
  background: var(--btn-autopilot-hover);
  transform: rotate(15deg);
}

.theme-icon {
  font-size: 1.15rem;
  line-height: 1;
  transition: transform 0.4s cubic-bezier(0.34, 1.56, 0.64, 1);
  display: inline-block;
}

.theme-icon.is-light {
  transform: rotate(360deg);
}

/* ─── Body ─── */
.app-body {
  display: flex;
  flex: 1;
  gap: 0;
  overflow: hidden;
}

/* ─── Sidebar ─── */
.sidebar {
  width: 300px;
  min-width: 280px;
  background: var(--bg-surface);
  border-right: 1px solid var(--border);
  padding: 1.25rem;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  transition: background 0.3s ease, border-color 0.3s ease;
}

.sidebar-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 1.25rem;
  transition: background 0.3s ease, border-color 0.3s ease;
}

.sidebar-card h3 {
  font-size: 0.95rem;
  font-weight: 600;
  margin-bottom: 1rem;
}

.form-group {
  margin-bottom: 0.85rem;
}

.form-group label {
  display: block;
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--text-secondary);
  margin-bottom: 0.3rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.form-group select,
.form-group input {
  width: 100%;
  background: var(--bg-input);
  border: 1px solid var(--border);
  color: var(--text-primary);
  padding: 0.55rem 0.75rem;
  border-radius: 8px;
  font-size: 0.85rem;
  font-family: inherit;
  transition: border-color 0.2s, background 0.3s ease, color 0.3s ease;
}

.form-group select:focus,
.form-group input:focus {
  outline: none;
  border-color: var(--accent);
}

.create-btn {
  width: 100%;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #fff;
  border: none;
  padding: 0.7rem;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.2s;
  margin-top: 0.25rem;
}

.create-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px var(--accent-hover);
}

.create-btn:active { transform: translateY(0); }

/* ─── Легенда ─── */
.legend-items {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.8rem;
}

.legend-icon { font-size: 1rem; }
.legend-label { flex: 1; color: var(--text-primary); }
.legend-rate { color: var(--text-muted); font-size: 0.72rem; }

/* ─── Main ─── */
.main-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* ─── Documents panel ─── */
.documents-panel {
  flex: 1;
  overflow-y: auto;
  padding: 1.25rem;
}

.panel-header {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 1rem;
}

.panel-header h2 {
  font-size: 1.1rem;
  font-weight: 600;
  margin: 0;
}

.panel-count {
  background: var(--panel-count-bg);
  border: 1px solid var(--panel-count-border);
  border-radius: 20px;
  padding: 0.15rem 0.55rem;
  font-size: 0.72rem;
  color: var(--text-secondary);
  transition: background 0.3s ease, border-color 0.3s ease;
}

.documents-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

/* ─── Document card ─── */
.doc-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 1rem;
  transition: all 0.25s ease;
}

.doc-card:hover {
  border-color: var(--border-hover);
}

.doc-card.doc-error {
  border-left: 3px solid var(--danger);
  background: var(--danger-bg);
}

.doc-card.doc-done {
  border-left: 3px solid var(--success);
}

.doc-card.doc-processing {
  border-left: 3px solid var(--accent);
}

.doc-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 0.75rem;
}

.doc-info {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex-wrap: wrap;
}

.doc-type {
  font-weight: 600;
  font-size: 0.9rem;
}

.doc-number {
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-family: monospace;
}

.doc-cp {
  color: var(--text-muted);
  font-size: 0.8rem;
}

.doc-amount {
  font-weight: 600;
  font-size: 0.9rem;
  color: var(--accent-text);
  white-space: nowrap;
}

/* ─── Pipeline ─── */
.doc-pipeline {
  display: flex;
  gap: 2px;
  margin-bottom: 0.6rem;
}

.pipeline-step {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.35rem 0.5rem;
  border-radius: 6px;
  font-size: 0.7rem;
  background: var(--bg-surface);
  color: var(--text-muted);
  transition: all 0.3s;
}

.pipeline-step .step-icon { font-size: 0.85rem; }
.pipeline-step .step-label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.step-done {
  background: var(--success-surface);
  color: var(--success);
}

.step-active {
  background: var(--accent-surface);
  color: var(--accent-text);
  animation: stepPulse 1.2s ease-in-out infinite;
}

@keyframes stepPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

.step-error {
  background: var(--danger-surface);
  color: var(--danger);
}

/* ─── Error message ─── */
.doc-error-msg {
  padding: 0.5rem 0.75rem;
  background: var(--danger-msg-bg);
  border-radius: 6px;
  font-size: 0.78rem;
  color: var(--danger-msg-text);
  margin-bottom: 0.5rem;
  line-height: 1.4;
}

.doc-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.doc-time {
  font-size: 0.72rem;
  color: var(--text-muted);
}

.doc-status-label {
  font-size: 0.75rem;
  font-weight: 600;
}

.status-completed { color: var(--success); }
.status-error { color: var(--danger); }
.status-processing { color: var(--accent-text); }
.status-pending { color: var(--text-secondary); }

/* ─── Empty state ─── */
.empty-documents {
  text-align: center;
  padding: 3rem 1rem;
  color: var(--text-muted);
}

.empty-icon { font-size: 3rem; margin-bottom: 0.75rem; }
.empty-documents p { font-size: 0.95rem; }
.empty-hint { font-size: 0.8rem; margin-top: 0.5rem; }

/* ─── Log panel ─── */
.log-panel {
  height: 220px;
  min-height: 180px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  transition: border-color 0.3s ease;
}

.log-header {
  background: var(--bg-surface);
  padding: 0.6rem 1rem;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  border-bottom: 1px solid var(--border);
  transition: background 0.3s ease, border-color 0.3s ease;
}

.log-dots {
  display: flex;
  gap: 0.35rem;
}

.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
}

.dot-red { background: #ff5f56; }
.dot-yellow { background: #ffbd2e; }
.dot-green { background: #27c93f; }

.log-title {
  font-size: 0.78rem;
  color: var(--text-muted);
  font-family: monospace;
  flex: 1;
}

.log-clear {
  background: none;
  border: 1px solid var(--border);
  color: var(--text-muted);
  padding: 0.2rem 0.5rem;
  border-radius: 4px;
  font-size: 0.7rem;
  cursor: pointer;
  font-family: inherit;
  transition: color 0.2s, border-color 0.2s;
}

.log-clear:hover { color: var(--text-secondary); border-color: var(--border-hover); }

.log-body {
  flex: 1;
  overflow-y: auto;
  padding: 0.5rem 1rem;
  font-family: 'JetBrains Mono', 'Fira Code', 'Consolas', monospace;
  font-size: 0.78rem;
  background: var(--bg-log);
  transition: background 0.3s ease;
}

.log-entry {
  padding: 0.15rem 0;
  line-height: 1.5;
}

.log-time {
  color: var(--text-muted);
  margin-right: 0.5rem;
}

.log-info .log-msg { color: var(--text-log); }
.log-success .log-msg { color: var(--success); }
.log-error .log-msg { color: var(--danger); font-weight: 500; }
.log-warning .log-msg { color: var(--warning); }

.log-empty {
  color: var(--text-log-empty);
  font-style: italic;
  text-align: center;
  margin-top: 1.5rem;
}

/* ─── Responsive ─── */
@media (max-width: 900px) {
  .app-body { flex-direction: column; }
  .sidebar {
    width: 100%;
    min-width: 0;
    flex-direction: row;
    flex-wrap: wrap;
    border-right: none;
    border-bottom: 1px solid var(--border);
  }
  .sidebar-card { flex: 1; min-width: 260px; }
}

/* ─── Heartbeat panel ─── */
.heartbeat-card {
  border-top: 2px solid var(--accent);
}

.heartbeat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.5rem;
}

.heartbeat-header h3 {
  margin-bottom: 0;
}

.heartbeat-toggle {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #fff;
  border: none;
  padding: 0.35rem 0.75rem;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.2s;
}

.heartbeat-toggle:hover {
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(99,102,241,0.3);
}

.heartbeat-toggle.active {
  background: linear-gradient(135deg, #dc2626, #ef4444);
}

.heartbeat-desc {
  font-size: 0.72rem;
  color: var(--text-muted);
  margin-bottom: 0.75rem;
}

.services-list {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.svc-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 0.6rem;
  background: var(--bg-input);
  border-radius: 8px;
  border: 1px solid var(--border);
  transition: all 0.2s;
}

.svc-item.offline {
  border-color: var(--danger);
  background: rgba(239,68,68,0.06);
}

.svc-indicator {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.svc-indicator.online {
  background: #22c55e;
  box-shadow: 0 0 6px rgba(34,197,94,0.5);
  animation: svc-pulse 2s ease-in-out infinite;
}

.svc-indicator.offline {
  background: #ef4444;
  box-shadow: 0 0 6px rgba(239,68,68,0.5);
  animation: svc-blink 1s ease-in-out infinite;
}

@keyframes svc-pulse {
  0%, 100% { box-shadow: 0 0 4px rgba(34,197,94,0.3); }
  50% { box-shadow: 0 0 10px rgba(34,197,94,0.6); }
}

@keyframes svc-blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.3; }
}

.svc-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.svc-label {
  font-size: 0.8rem;
  font-weight: 500;
}

.svc-name {
  font-size: 0.65rem;
  color: var(--text-muted);
  font-family: 'JetBrains Mono', monospace;
}

.svc-toggle-btn {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-secondary);
  font-size: 0.7rem;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
  flex-shrink: 0;
}

.svc-toggle-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.svc-toggle-btn.btn-stop:hover:not(:disabled) {
  background: rgba(239,68,68,0.1);
  border-color: #ef4444;
  color: #ef4444;
}

.svc-toggle-btn.btn-start:hover:not(:disabled) {
  background: rgba(34,197,94,0.1);
  border-color: #22c55e;
  color: #22c55e;
}
</style>
