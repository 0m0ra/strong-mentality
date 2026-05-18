# Карта соответствия системе оценивания

Документ показывает, какие пункты системы оценивания реализованы в проекте, где находится код и что именно можно показать при защите.

## Краткая сводка

| Пункт оценивания | Статус | Где реализовано |
|---|---:|---|
| Использование Redis | Сделано | `database/crud.py`, `config.py`, `docker-compose.yml` |
| Использование Celery | Сделано | `celery_app.py`, `database/crud.py`, `docker-compose.yml` |
| Применение MQ брокера | Сделано | `celery_app.py`, `database/crud.py` |
| Метрики и логирование | Сделано | `services/metrics.py`, `bot/main.py`, `celery_app.py` |
| S3 хранилище | Сделано | `services/s3_storage.py`, `bot/main.py`, `config.py`, `docker-compose.yml` |
| Настройка CI/CD для бота | Сделано | `.github/workflows/ci.yml` |
| Другое | Сделано | `database/crud.py`, `tests/test_ranking.py`, `Dockerfile`, `README.MD` |
| Этапы продукта 12+ баллов | В основном сделано | `README.MD`, `bot/main.py`, `database/models.py`, `database/base.py`, `database/crud.py`, `tests/test_ranking.py` |
| Нагрузочное тестирование JMeter | Не сделано | Можно добавить отдельно при необходимости |

---

## 1. Использование Redis


Redis используется не только для Celery, но и как отдельный кэш анкет и хранилище событий через Redis Stream.

### Что реализовано

- Кэширование списка анкет для пользователя по ключу `profiles:{user_id}`.
- TTL кэша: 300 секунд.
- Инвалидация кэша после изменения анкеты, лайка, пропуска и загрузки фото.
- Fallback-логика: если Redis недоступен, бот продолжает работать через базу данных.
- Redis Stream `dating_bot:events` для доменных событий.

### Где смотреть код

- `config.py`
  - `REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")`

- `database/crud.py`
  - `redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)`
  - `cache_get(...)`
  - `cache_setex(...)`
  - `cache_delete(...)`
  - `cache_keys(...)`
  - `list_ranked_profiles(...)`
  - `invalidate_profiles_cache(...)`

### Примеры реализации

```python
cache_key = f"profiles:{user_id}"
cached = cache_get(cache_key)
if cached:
    return json.loads(cached)
```

```python
cache_setex(cache_key, 300, json.dumps(profiles, ensure_ascii=False, default=str))
```

---

## 2. Использование Celery

Celery используется для фонового пересчёта рейтингов пользователей.

### Что реализовано

- Celery app с Redis broker/backend.
- Фоновая задача `recalculate_ratings`.
- Задача вызывает бизнес-логику пересчёта всех рейтингов.
- После выполнения обновляется метрика количества обработанных пользователей.

### Где смотреть код

- `celery_app.py`
  - `celery_app = Celery('dating_bot', broker=REDIS_URL, backend=REDIS_URL)`
  - `@celery_app.task(name="recalculate_ratings")`
  - `recalculate_ratings()`

- `database/crud.py`
  - `recalculate_all_ratings(session)`

- `docker-compose.yml`
  - сервис `celery_worker`

### Пример реализации

```python
@celery_app.task(name="recalculate_ratings")
def recalculate_ratings():
    async def runner():
        async with AsyncSessionLocal() as session:
            count = await recalculate_all_ratings(session)
            last_rating_recalculation_users.set(count)
            return count

    return asyncio.run(runner())
```

---

## 3. Применение MQ брокера


Есть два применения брокерной/очередной инфраструктуры:

- Redis как broker/backend для Celery.
- Redis Stream `dating_bot:events` как очередь доменных событий.

Это лучше, чем использование Redis только для Celery, потому что события лайков, пропусков и мэтчей публикуются отдельно.

### Что реализовано

- Событие `like_created` при лайке.
- Событие `skip_created` при пропуске анкеты.
- Событие `match_created` при взаимном лайке.

### Где смотреть код

- `celery_app.py`
  - Redis используется как broker/backend.

- `database/crud.py`
  - `publish_event(event_type, payload)`
  - вызовы `publish_event("like_created", ...)`
  - вызовы `publish_event("skip_created", ...)`
  - вызовы `publish_event("match_created", ...)`

### Пример реализации

```python
def publish_event(event_type: str, payload: dict) -> None:
    try:
        redis_client.xadd("dating_bot:events", {"type": event_type, "payload": json.dumps(payload, default=str)})
    except RedisError:
        return None
```

---

## 4. Метрики и логирование


В проекте есть Prometheus-метрики и логирование ключевых действий пользователя.

### Что реализовано

Метрики:

- Количество запусков `/start`.
- Количество показанных анкет.
- Количество лайков.
- Количество пропусков.
- Количество мэтчей.
- Количество сохранённых анкет.
- Количество пользователей, обработанных последним Celery-пересчётом рейтинга.

Логирование:

- Запуск `/start`.
- Сохранение профиля.
- Показ анкеты.
- Лайк.
- Пропуск.
- Загрузка фото.

### Где смотреть код

- `services/metrics.py`
  - `bot_starts_total`
  - `profiles_viewed_total`
  - `likes_total`
  - `skips_total`
  - `matches_total`
  - `registered_users_total`
  - `last_rating_recalculation_users`

- `bot/main.py`
  - `logging.basicConfig(level=logging.INFO)`
  - `logger = logging.getLogger(__name__)`
  - `bot_starts_total.inc()`
  - `profiles_viewed_total.inc()`
  - `likes_total.inc()`
  - `skips_total.inc()`
  - `matches_total.inc()`
  - `registered_users_total.inc()`

- `celery_app.py`
  - `last_rating_recalculation_users.set(count)`

### Пример реализации

```python
bot_starts_total.inc()
logger.info("start command", extra={"telegram_id": message.from_user.id})
```

```python
likes_total.inc()
logger.info("like sent", extra={"from_id": from_id, "target_id": target_id})
```

---

## 5. S3 хранилище



Для хранения фотографий используется MinIO как S3-compatible storage.

### Что реализовано

- Подключение к MinIO через переменные окружения.
- Автоматическое создание bucket при необходимости.
- Загрузка фото пользователя в bucket.
- Сохранение object name в профиле пользователя.
- Фото влияет на первичный рейтинг анкеты.

### Где смотреть код

- `config.py`
  - `MINIO_ENDPOINT`
  - `MINIO_ACCESS_KEY`
  - `MINIO_SECRET_KEY`
  - `MINIO_BUCKET`

- `services/s3_storage.py`
  - `_client()`
  - `ensure_bucket()`
  - `upload_photo(user_id, data, content_type="image/jpeg")`

- `bot/main.py`
  - обработчик `@dp.message(F.photo)`
  - `process_photo(message)`
  - `upload_photo(...)`
  - `add_user_photo(...)`

- `database/crud.py`
  - `add_user_photo(...)`
  - `calculate_primary_rating(...)`

- `docker-compose.yml`
  - сервис `minio`

### Пример реализации

```python
def upload_photo(user_id: int, data: bytes, content_type: str = "image/jpeg") -> str | None:
    object_name = f"profiles/{user_id}/{uuid4()}.jpg"
    try:
        ensure_bucket()
        client = _client()
        client.put_object(MINIO_BUCKET, object_name, BytesIO(data), length=len(data), content_type=content_type)
        return object_name
    except S3Error:
        return None
```

---

## 6. Настройка CI/CD для бота



Настроен GitHub Actions workflow для проверки проекта.

### Что реализовано

- Запуск workflow на `push`.
- Запуск workflow на `pull_request`.
- Установка Python 3.11.
- Установка зависимостей из `requirements.txt`.
- Проверка компиляции Python-файлов.
- Запуск unit-тестов.

### Где смотреть код

- `.github/workflows/ci.yml`

### Пример реализации

```yaml
- name: Compile project
  run: python -m compileall bot database services celery_app.py config.py

- name: Run unit tests
  run: python -m unittest discover -s tests
```

---

## 7. Другое: дополнительные архитектурные решения



В проекте есть дополнительные решения, которые можно показать как архитектурные улучшения.

### Что реализовано

- Отдельный CRUD/service layer вместо хранения всей бизнес-логики в Telegram handlers.
- Трёхуровневая система рейтинга.
- Unit-тесты рейтинга.
- Dockerfile для контейнеризации.
- Docker Compose для Redis, MinIO, bot и Celery worker.
- README с архитектурой, ER-диаграммой, запуском и ручными тестами.
- Redis fallback: бот не падает при недоступном Redis.

### Где смотреть код

- `database/crud.py`
  - вся бизнес-логика анкет, лайков, skip, match, рейтинга и кэша.

- `bot/main.py`
  - только Telegram handlers и вызовы сервисного слоя.

- `tests/test_ranking.py`
  - unit-тесты рейтинговой модели.

- `Dockerfile`
  - сборка образа бота.

- `docker-compose.yml`
  - локальная инфраструктура.

- `README.MD`
  - описание архитектуры и ручных тестов.

---



## Планирование и проектирование



### Что реализовано

- Описание сервисов.
- Архитектурная схема.
- ER-диаграмма базы данных.
- Описание рейтинговой модели.
- Инструкция запуска.
- Ручные тесты.

### Где смотреть

- `README.MD`
  - раздел `Реализованные сервисы`
  - раздел `Архитектура`
  - раздел `Схема данных`
  - раздел `Рейтинг`
  - раздел `Ручные тесты для зачёта`

---

## Разработка базовой функциональности



### Что реализовано

- Telegram bot service на `aiogram 3`.
- Команда `/start`.
- Регистрация пользователя по Telegram user id.
- FSM-сценарий регистрации анкеты.
- Главное меню.
- Просмотр своей анкеты.
- Редактирование анкеты.
- Просмотр других анкет.
- Лайк и пропуск.

### Где смотреть код

- `bot/main.py`
  - `start_handler(...)`
  - `Registration(StatesGroup)`
  - `process_age(...)`
  - `process_gender(...)`
  - `process_city(...)`
  - `process_bio(...)`
  - `my_profile(...)`
  - `show_next_profile(...)`
  - `process_like(...)`
  - `process_skip(...)`

---

## 3. Система анкет и ранжирования



### Что реализовано

- CRUD анкеты пользователя.
- Добавление лайков.
- Добавление пропусков.
- Создание мэтча при взаимном лайке.
- Добавление фото в анкету.
- Ранжированная выдача анкет по рейтингу.
- Исключение уже лайкнутых и пропущенных анкет.
- Учет предпочтений пользователя: пол, город, возрастной диапазон.

### Где смотреть код

- `database/crud.py`
  - `get_user(...)`
  - `upsert_user_profile(...)`
  - `list_ranked_profiles(...)`
  - `add_like(...)`
  - `add_skip(...)`
  - `add_user_photo(...)`

---

##  Рейтинговый алгоритм



Реализованы все три уровня рейтинга из ТЗ.

### Уровень 1: первичный рейтинг

Учитывает:

- заполненность анкеты;
- количество фото;
- предпочтения пользователя.

Где смотреть:

- `database/crud.py`
  - `calculate_primary_rating(user)`

### Уровень 2: поведенческий рейтинг

Учитывает:

- полученные лайки;
- пропуски;
- соотношение лайков и пропусков;
- мэтчи;
- начатые диалоги;
- активность по времени.

Где смотреть:

- `database/crud.py`
  - `calculate_behavioral_rating(user)`

### Уровень 3: комбинированный рейтинг

Учитывает:

- первичный рейтинг;
- поведенческий рейтинг;
- реферальный бонус.

Где смотреть:

- `database/crud.py`
  - `calculate_combined_rating(user)`

---

## База данных настроена и работает



### Что реализовано

- SQLAlchemy 2 async setup.
- SQLite по умолчанию.
- Возможность использовать другую БД через `DATABASE_URL`.
- Таблица пользователей.
- Таблица лайков.
- Таблица пропусков.
- Таблица мэтчей.
- Unique constraints для защиты от дублей.
- Инициализация схемы при запуске.

### Где смотреть код

- `database/models.py`
  - `User`
  - `Like`
  - `Skip`
  - `Match`

- `database/base.py`
  - `engine = create_async_engine(DATABASE_URL, echo=False)`
  - `AsyncSessionLocal`
  - `init_db()`

- `config.py`
  - `DATABASE_URL`

---

## Бот работает, ручные тесты выдерживает



### Что можно проверить руками

- `/start` создаёт новую анкету.
- Повторный `/start` открывает главное меню.
- Регистрация сохраняет Telegram user id в БД.
- `My profile` показывает профиль и рейтинг.
- `View profiles` показывает анкеты.
- `Like` сохраняет лайк.
- Взаимный лайк создаёт match.
- `Skip` сохраняет пропуск.
- Отправка фото загружает файл в MinIO.
- Celery task пересчитывает рейтинг.

### Где смотреть

- `README.MD`
  - раздел `Ручные тесты для зачёта`

- `bot/main.py`
  - все handlers бота.

---

## Нагрузочное тестирование Apache JMeter



### Комментарий

В текущем проекте нагрузочное тестирование через Apache JMeter не реализовано. Если потребуется, можно добавить отдельный JMeter test plan или альтернативный load-test сценарий, но это нужно согласовать отдельно, потому что бот работает через Telegram API, а не через обычный HTTP endpoint.

---

# Файлы, которые стоит показать преподавателю

## Основные файлы реализации

- `bot/main.py` — Telegram bot handlers, регистрация, меню, лайки, skip, фото, метрики и логирование.
- `database/models.py` — схема данных.
- `database/base.py` — подключение и инициализация БД.
- `database/crud.py` — бизнес-логика, CRUD, рейтинг, Redis cache, Redis Stream events.
- `celery_app.py` — Celery app и задача пересчёта рейтингов.
- `services/metrics.py` — Prometheus метрики.
- `services/s3_storage.py` — MinIO/S3 загрузка фото.
- `.github/workflows/ci.yml` — CI pipeline.
- `docker-compose.yml` — Redis, MinIO, bot, Celery worker.
- `Dockerfile` — контейнеризация бота.
- `tests/test_ranking.py` — unit-тесты рейтинга.
- `README.MD` — архитектура, схема, запуск, ручные тесты.

## Команды проверки

```bash
python -m compileall bot database services tests celery_app.py config.py
python -m unittest discover -s tests
```

Последний прогон проверок:

- `compileall` — успешно.
- `unittest` — 3 теста, успешно.
