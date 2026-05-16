from celery import Celery
import asyncio

from config import REDIS_URL
from database.base import AsyncSessionLocal
from database.crud import recalculate_all_ratings
from services.metrics import last_rating_recalculation_users

celery_app = Celery('dating_bot', broker=REDIS_URL, backend=REDIS_URL)


@celery_app.task(name="recalculate_ratings")
def recalculate_ratings():
    async def runner():
        async with AsyncSessionLocal() as session:
            count = await recalculate_all_ratings(session)
            last_rating_recalculation_users.set(count)
            return count

    return asyncio.run(runner())

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='Europe/Moscow',
    enable_utc=True,
    broker_connection_retry_on_startup=True,   # убирает предупреждение
)