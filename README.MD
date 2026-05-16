# Dating Bot — Telegram (HeartLinkBot)

Telegram-бот для знакомств с анкетами, трёхуровневым рейтингом, Redis-кэшем, Celery-задачами, Redis Streams как MQ, S3-хранилищем фото, Prometheus-метриками и полным Docker-окружением.

---

## Реализованные сервисы

- **Bot service**: `aiogram 3`, команды, callback-кнопки, FSM-регистрация.
- **Database layer**: `SQLAlchemy 2`, SQLite по умолчанию (совместимо с PostgreSQL через `DATABASE_URL`), модели `User`, `Like`, `Skip`, `Match`.
- **CRUD/service layer**: `database/crud.py` — бизнес-логика анкет, лайков, пропусков, мэтчей, рейтинга и кэша.
- **Redis**: кэш выдачи анкет `profiles:{user_id}` с TTL 300 секунд + инвалидация; брокер и бэкенд Celery.
- **Redis Streams**: MQ-брокер событий (`dating_bot:events`) — публикация событий `like_created`, `skip_created`, `match_created` через `xadd`.
- **Celery**: периодическая задача `recalculate_ratings` для пересчёта рейтингов всех анкет.
- **S3/MinIO**: загрузка фотографий из Telegram в bucket `photos`, сохранение object name в анкете.
- **Метрики**: `prometheus-client` — counters и gauge для ключевых действий бота.
- **Логирование**: структурированные логи через стандартный `logging` с контекстными полями.
- **CI/CD**: GitHub Actions — компиляция проекта и запуск unit-тестов при каждом push/PR.

---

## Архитектура

```mermaid
flowchart TD
    TG[Telegram Bot API] --> BOT[Bot Service: aiogram handlers + FSM]
    BOT --> CRUD[CRUD/Ranking Service]
    CRUD --> DB[(SQLite / PostgreSQL)]
    CRUD --> REDIS[(Redis — кэш анкет profiles:{user_id})]
    CRUD --> STREAM[(Redis Streams — MQ events dating_bot:events)]
    BOT --> S3[(MinIO / S3 — фото профилей)]
    CELERY[Celery Worker] --> CRUD
    CELERY --> REDIS[(Redis — broker/backend)]
    CI[GitHub Actions] --> CHECKS[compileall + unit tests]
```

---

## Схема данных

```mermaid
erDiagram
    USERS {
        int id PK
        varchar username
        int age
        varchar gender
        varchar city
        varchar bio
        json photos
        float rating
        float primary_rating
        float behavioral_rating
        int likes_received
        int skips_received
        int matches
        int dialogs_started
        int referrals_count
        varchar preferred_gender
        varchar preferred_city
        int min_age
        int max_age
        timestamp last_active_at
        boolean is_active
        timestamp created_at
    }

    LIKES {
        int id PK
        int from_user_id FK
        int to_user_id FK
        timestamp created_at
    }

    SKIPS {
        int id PK
        int from_user_id FK
        int to_user_id FK
        timestamp created_at
    }

    MATCHES {
        int id PK
        int user1_id FK
        int user2_id FK
        boolean dialog_started
        timestamp created_at
    }

    USERS ||--o{ LIKES : sends
    USERS ||--o{ SKIPS : sends
    USERS ||--o{ MATCHES : participates
```

---

## Система рейтинга

### Уровень 1 — Первичный рейтинг (`calculate_primary_rating`)

| Фактор | Вес |
|--------|-----|
| Заполненность анкеты (возраст, пол, город, описание) | до 35 баллов |
| Количество фотографий (до 3 фото × 5) | до 15 баллов |
| Заполненность предпочтений (пол, город, возраст) | до 25 баллов |

```
profile_score  = (заполненных полей / 4) × 35
photo_score    = min(кол-во фото, 3) × 5
pref_score     = (заполненных предпочтений / 4) × 25
primary_rating = min(100, 25 + profile_score + photo_score + pref_score)
```

### Уровень 2 — Поведенческий рейтинг (`calculate_behavioral_rating`)

| Фактор | Вес |
|--------|-----|
| Соотношение лайков и пропусков | до 35 баллов |
| Количество взаимных мэтчей (до 20) | до 30 баллов |
| Количество начатых диалогов (до 10) | до 10 баллов |
| Активность в вечернее время (18–23 ч) | 5–10 баллов |

```
like_ratio         = likes / (likes + skips)
match_score        = min(matches, 20) × 1.5
dialog_score       = min(dialogs_started, 10)
behavioral_rating  = min(100, 20 + like_ratio×35 + match_score + dialog_score + activity_score)
```

### Уровень 3 — Комбинированный рейтинг (`calculate_combined_rating`)

```
referral_bonus  = min(referrals_count, 10) × 1.5
rating          = min(100, primary×0.45 + behavioral×0.45 + referral_bonus)
```

Рейтинг пересчитывается автоматически при каждом лайке, скипе, загрузке фото и сохранении анкеты.

---

## Redis Streams — MQ брокер событий

`database/crud.py` → `publish_event()`

При каждом взаимодействии публикуется событие в stream `dating_bot:events`:

| Событие | Когда |
|---------|-------|
| `like_created` | пользователь поставил лайк |
| `skip_created` | пользователь пропустил анкету |
| `match_created` | образовался взаимный мэтч |

```python
redis_client.xadd("dating_bot:events", {
    "type": event_type,
    "payload": json.dumps(payload)
})
```

Redis используется в двух независимых ролях: кэш анкет и MQ-брокер событий.

---

## Метрики (Prometheus)

`services/metrics.py`

| Метрика | Тип | Описание |
|---------|-----|----------|
| `dating_bot_starts_total` | Counter | Команды /start |
| `dating_bot_profiles_viewed_total` | Counter | Показанные анкеты |
| `dating_bot_likes_total` | Counter | Лайки |
| `dating_bot_skips_total` | Counter | Пропуски |
| `dating_bot_matches_total` | Counter | Матчи |
| `dating_bot_registered_users_total` | Counter | Созданные профили |
| `dating_bot_last_rating_recalculation_users` | Gauge | Пользователей в последнем пересчёте |

---

## Соответствие системе оценивания

| Пункт | Технология | Реализация | Файл |
|-------|-----------|------------|------|
| 1 | Рейтинг (все 3 уровня) | calculate_primary/behavioral/combined_rating | database/crud.py |
| 2 | Redis | Кэш анкет (TTL 300s) + broker/backend Celery | database/crud.py |
| 3 | Celery | Задача recalculate_ratings | celery_app.py |
| 4 | MQ брокер | Redis Streams xadd, stream dating_bot:events | database/crud.py |
| 5 | Метрики и логирование | prometheus-client counters/gauge + structured logging | services/metrics.py, bot/main.py |
| 6 | S3 хранилище | MinIO, загрузка фото, bucket photos | services/s3_storage.py |
| 7 | CI/CD | GitHub Actions: compileall + unittest | .github/workflows/ci.yml |

---

## Структура проекта

```
dating-bot/
│
├── bot/
│   └── main.py                  # Точка входа бота. Все aiogram-хендлеры: /start,
│                                #   регистрация (FSM), просмотр анкет, лайк/скип,
│                                #   загрузка фото, главное меню. Здесь же
│                                #   инкрементируются Prometheus-метрики и пишутся логи.
│
├── database/
│   ├── models.py                # SQLAlchemy-модели: User, Like, Skip, Match.
│   │                            #   Описывает схему всех таблиц БД.
│   ├── base.py                  # Подключение к БД (AsyncEngine, AsyncSession).
│   │                            #   Функция init_db() — создание таблиц при старте,
│   │                            #   миграция колонок для SQLite через ALTER TABLE.
│   └── crud.py                  # Вся бизнес-логика: CRUD анкет, алгоритм рейтинга
│                                #   (все 3 уровня), кэш Redis, публикация событий
│                                #   в Redis Streams, обработка лайков/скипов/матчей.
│
├── services/
│   ├── metrics.py               # Определение Prometheus-метрик (Counter, Gauge).
│   │                            #   Импортируется в bot/main.py и celery_app.py.
│   └── s3_storage.py            # Клиент MinIO/S3: загрузка фото, создание bucket.
│                                #   Функция upload_photo() возвращает object name.
│
├── tests/
│   └── test_ranking.py          # Unit-тесты на функции рейтинга:
│                                #   calculate_primary_rating, calculate_behavioral_rating,
│                                #   calculate_combined_rating.
│
├── .github/
│   └── workflows/
│       └── ci.yml               # GitHub Actions: установка зависимостей,
│                                #   компиляция проекта, запуск unit-тестов.
│
├── celery_app.py                # Инициализация Celery, задача recalculate_ratings —
│                                #   пересчёт рейтингов всех пользователей в БД.
├── config.py                    # Загрузка переменных окружения из .env:
│                                #   BOT_TOKEN, DATABASE_URL, REDIS_URL, MinIO-настройки.
├── docker-compose.yml           # Оркестрация: redis, minio, bot, celery_worker.
├── Dockerfile                   # Образ для контейнеров bot и celery_worker.
├── requirements.txt             # Зависимости: aiogram, sqlalchemy, redis, celery,
│                                #   minio, prometheus-client и др.
├── dating_bot.db                # SQLite-база данных (создаётся автоматически).
└── .env                         # Переменные окружения (не коммитить в git).
```

---

## Запуск локально

### 1. Создать `.env`

```env
BOT_TOKEN=your_telegram_bot_token
DATABASE_URL=sqlite+aiosqlite:///./dating_bot.db
REDIS_URL=redis://localhost:6379/0
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=photos
```

### 2. Установить зависимости

```bash
pip install -r requirements.txt
```

### 3. Запустить весь стек через Docker

```bash
docker compose up --build
```

Поднимает: Redis, MinIO, бота и Celery worker.

Или только инфраструктуру (без бота в контейнере):

```bash
docker compose up redis minio
python bot/main.py
```

### 4. Запустить Celery worker вручную

```bash
celery -A celery_app.celery_app worker --loglevel=info
```

### 5. Запустить Celery beat (периодический пересчёт рейтингов)

```bash
celery -A celery_app.celery_app beat --loglevel=info
```

---

## Тесты

```bash
# Компиляция (проверка синтаксиса)
python -m compileall bot database services celery_app.py config.py

# Unit-тесты рейтинга
python -m unittest discover -s tests
```

---

## Ручные тесты для зачёта

- `/start` создаёт новую анкету по Telegram `id`.
- Повторный `/start` открывает главное меню.
- **Моя анкета** показывает общий, первичный и поведенческий рейтинг.
- **Смотреть анкеты** показывает ранжированные анкеты из БД.
- **Лайк** увеличивает поведенческие показатели и создаёт мэтч при взаимности.
- **Пропустить** сохраняет skip и исключает анкету из дальнейшей выдачи.
- Отправка фото сохраняет файл в MinIO/S3 и повышает первичный рейтинг.
- Остановка Redis не ломает бота: выдача продолжает работать через БД (graceful degradation).
- Celery task `recalculate_ratings` пересчитывает рейтинг всех пользователей.
