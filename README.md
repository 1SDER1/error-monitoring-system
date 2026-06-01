# Error Monitoring System

Система мониторинга ошибок для корпоративного электронного документооборота. Обеспечивает сбор, агрегацию и анализ ошибок в реальном времени с уведомлениями через Telegram и VK.

## Архитектура

- **API** — FastAPI-сервер для приёма ошибок и управления правилами
- **Worker** — Celery-воркер для асинхронной обработки ошибок, upsert-логики и отправки уведомлений
- **Beat** — Celery Beat для периодических задач (heartbeat-мониторинг)
- **PostgreSQL** — хранение данных об ошибках, инцидентах и правилах
- **Redis** — брокер сообщений для Celery
- **Demo App** — Vue.js-приложение для демонстрации генерации ошибок

## Быстрый старт

### Требования
- Docker и Docker Compose
- Node.js (для demo-app)

### Запуск мониторинга

```bash
cd monitoring

# Скопируйте и настройте переменные окружения
cp .env.example .env
# Отредактируйте .env — укажите токены Telegram и VK

# Запустите все сервисы
docker-compose up --build
```

API будет доступен на `http://localhost:8000`

### Запуск демо-приложения

```bash
cd demo-app
npm install
npm run dev
```

## Структура проекта

```
├── monitoring/              # Бэкенд системы мониторинга
│   ├── app/
│   │   ├── api/v1/          # REST API эндпоинты
│   │   ├── core/            # Конфигурация, БД, безопасность
│   │   ├── models/          # SQLAlchemy модели
│   │   ├── schemas/         # Pydantic схемы
│   │   ├── services/        # Бизнес-логика (fingerprint, heartbeat, уведомления)
│   │   ├── worker/          # Celery задачи (upsert, алертинг)
│   │   └── main.py          # Точка входа FastAPI
│   ├── templates/           # HTML-шаблоны дашборда
│   ├── scripts/             # Скрипты эмуляции и нагрузочного тестирования
│   ├── docker-compose.yaml
│   ├── Dockerfile.api
│   ├── Dockerfile.worker
│   └── requirements.txt
├── demo-app/                # Vue.js демо-фронтенд
│   ├── src/
│   └── package.json
└── README.md
```

## API Endpoints

| Метод  | Путь                    | Описание                        |
|--------|-------------------------|---------------------------------|
| POST   | `/api/v1/errors`        | Приём ошибки                    |
| GET    | `/api/v1/errors`        | Список ошибок                   |
| POST   | `/api/v1/heartbeat`     | Heartbeat от сервиса            |
| GET    | `/api/v1/incidents`     | Список инцидентов               |
| GET    | `/api/v1/rules`         | Бизнес-правила                  |
| POST   | `/api/v1/rules`         | Создание правила                |
| GET    | `/api/v1/report`        | Отчёт по ошибкам                |

## Технологический стек

- **Backend:** Python 3.11, FastAPI, SQLAlchemy, Celery
- **Database:** PostgreSQL 15, Redis 7
- **Frontend:** Vue.js 3, Vite
- **Инфраструктура:** Docker, Docker Compose
