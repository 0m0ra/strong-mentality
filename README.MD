# Dating Bot

 рабочий Telegram-бот знакомств 

## Описание проекта (Этап 1 — Планирование и проектирование)

### Цель
Создать упрощённый dating-бот с анкетами, лайками, матчами и системой рейтинга.

### Используемые технологии (только необходимые)
- **Python 3.11+**
- **FastAPI + aiogram 3.x** — основной бот
- **PostgreSQL** — основная база данных
- **Redis** — брокер и backend для Celery + кэш списков анкет на сессию пользователя
- **Celery** — отложенные задачи (пересчёт рейтинга)
- **MinIO (S3)** — хранение фотографий
- **Alembic** — миграции БД
- **Docker + docker-compose** — запуск всего одной командой

### Архитектура

```mermaid
flowchart TD
    subgraph Telegram
        TG[Telegram Webhook]
    end

    subgraph "Bot Service"
        BOT[FastAPI + aiogram 3.x]
    end

    subgraph Storage
        PG[(PostgreSQL)]
        S3[MinIO S3]
        REDIS[(Redis)]
    end

    subgraph Background
        CELERY[Celery Worker]
    end