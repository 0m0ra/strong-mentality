from datetime import datetime
import json

import redis
from redis.exceptions import RedisError
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import REDIS_URL
from database.models import Like, Match, Skip, User

redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)


def cache_get(key: str) -> str | None:
    try:
        return redis_client.get(key)
    except RedisError:
        return None


def cache_setex(key: str, ttl: int, value: str) -> None:
    try:
        redis_client.setex(key, ttl, value)
    except RedisError:
        return None


def cache_delete(*keys: str) -> None:
    if not keys:
        return None
    try:
        redis_client.delete(*keys)
    except RedisError:
        return None


def cache_keys(pattern: str) -> list[str]:
    try:
        return redis_client.keys(pattern)
    except RedisError:
        return []


def publish_event(event_type: str, payload: dict) -> None:
    try:
        redis_client.xadd("dating_bot:events", {"type": event_type, "payload": json.dumps(payload, default=str)})
    except RedisError:
        return None


def user_to_dict(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "age": user.age,
        "gender": user.gender,
        "city": user.city,
        "bio": user.bio,
        "photos": user.photos or [],
        "rating": user.rating or 50.0,
        "primary_rating": user.primary_rating or 50.0,
        "behavioral_rating": user.behavioral_rating or 50.0,
        "likes_received": user.likes_received or 0,
        "skips_received": user.skips_received or 0,
        "matches": user.matches or 0,
        "dialogs_started": user.dialogs_started or 0,
        "referrals_count": user.referrals_count or 0,
        "preferred_gender": user.preferred_gender,
        "preferred_city": user.preferred_city,
        "min_age": user.min_age,
        "max_age": user.max_age,
    }


def calculate_primary_rating(user: User) -> float:
    completed_fields = [user.age, user.gender, user.city, user.bio]
    profile_score = sum(1 for value in completed_fields if value) / len(completed_fields) * 35
    photo_score = min(len(user.photos or []), 3) * 5
    preference_fields = [user.preferred_gender, user.preferred_city, user.min_age, user.max_age]
    preference_score = sum(1 for value in preference_fields if value) / len(preference_fields) * 25
    return round(min(100.0, 25 + profile_score + photo_score + preference_score), 2)


def calculate_behavioral_rating(user: User) -> float:
    likes = user.likes_received or 0
    skips = user.skips_received or 0
    total_reactions = likes + skips
    like_ratio = likes / total_reactions if total_reactions else 0.5
    match_score = min(user.matches or 0, 20) * 1.5
    dialog_score = min(user.dialogs_started or 0, 10)
    activity_score = 10 if user.last_active_at and user.last_active_at.hour in range(18, 24) else 5
    return round(min(100.0, 20 + like_ratio * 35 + match_score + dialog_score + activity_score), 2)


def calculate_combined_rating(user: User) -> float:
    primary = calculate_primary_rating(user)
    behavioral = calculate_behavioral_rating(user)
    referral_bonus = min(user.referrals_count or 0, 10) * 1.5
    user.primary_rating = primary
    user.behavioral_rating = behavioral
    return round(min(100.0, primary * 0.45 + behavioral * 0.45 + referral_bonus), 2)


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    return (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()


async def upsert_user_profile(session: AsyncSession, telegram_user, data: dict, bio: str) -> User:
    user = await get_user(session, telegram_user.id)
    if not user:
        user = User(id=telegram_user.id, username=telegram_user.username)
        session.add(user)
    user.username = telegram_user.username
    user.age = data.get("age")
    user.gender = data.get("gender")
    user.city = data.get("city")
    user.bio = bio
    user.preferred_gender = "female" if user.gender == "male" else "male"
    user.preferred_city = user.city
    user.min_age = max(18, user.age - 5) if user.age else None
    user.max_age = user.age + 5 if user.age else None
    user.last_active_at = datetime.utcnow()
    user.rating = calculate_combined_rating(user)
    await session.commit()
    await session.refresh(user)
    invalidate_profiles_cache(user.id)
    return user


async def list_ranked_profiles(session: AsyncSession, user_id: int, limit: int = 10) -> list[dict]:
    cache_key = f"profiles:{user_id}"
    cached = cache_get(cache_key)
    if cached:
        return json.loads(cached)

    current_user = await get_user(session, user_id)
    if not current_user:
        return []

    liked_ids = select(Like.to_user_id).where(Like.from_user_id == user_id)
    skipped_ids = select(Skip.to_user_id).where(Skip.from_user_id == user_id)
    conditions = [User.id != user_id, User.is_active.is_(True), User.id.not_in(liked_ids), User.id.not_in(skipped_ids)]
    if current_user.preferred_gender:
        conditions.append(User.gender == current_user.preferred_gender)
    if current_user.preferred_city:
        conditions.append(User.city == current_user.preferred_city)
    if current_user.min_age:
        conditions.append(User.age >= current_user.min_age)
    if current_user.max_age:
        conditions.append(User.age <= current_user.max_age)

    result = await session.execute(select(User).where(and_(*conditions)).order_by(User.rating.desc()).limit(limit))
    profiles = [user_to_dict(user) for user in result.scalars().all()]
    if not profiles:
        result = await session.execute(
            select(User)
            .where(User.id != user_id, User.is_active.is_(True), User.id.not_in(liked_ids), User.id.not_in(skipped_ids))
            .order_by(User.rating.desc())
            .limit(limit)
        )
        profiles = [user_to_dict(user) for user in result.scalars().all()]
    cache_setex(cache_key, 300, json.dumps(profiles, ensure_ascii=False, default=str))
    return profiles


def invalidate_profiles_cache(*user_ids: int) -> None:
    for user_id in user_ids:
        cache_delete(f"profiles:{user_id}")


async def add_like(session: AsyncSession, from_user_id: int, to_user_id: int) -> bool:
    existing = (await session.execute(select(Like).where(Like.from_user_id == from_user_id, Like.to_user_id == to_user_id))).scalar_one_or_none()
    if existing:
        return False
    session.add(Like(from_user_id=from_user_id, to_user_id=to_user_id))
    publish_event("like_created", {"from_user_id": from_user_id, "to_user_id": to_user_id})
    target = await get_user(session, to_user_id)
    if target:
        target.likes_received = (target.likes_received or 0) + 1
        target.rating = calculate_combined_rating(target)
    mutual_like = (await session.execute(select(Like).where(Like.from_user_id == to_user_id, Like.to_user_id == from_user_id))).scalar_one_or_none()
    is_match = mutual_like is not None
    if is_match:
        user1_id, user2_id = sorted([from_user_id, to_user_id])
        match = (await session.execute(select(Match).where(Match.user1_id == user1_id, Match.user2_id == user2_id))).scalar_one_or_none()
        if not match:
            session.add(Match(user1_id=user1_id, user2_id=user2_id))
            publish_event("match_created", {"user1_id": user1_id, "user2_id": user2_id})
            for participant_id in (from_user_id, to_user_id):
                participant = await get_user(session, participant_id)
                if participant:
                    participant.matches = (participant.matches or 0) + 1
                    participant.rating = calculate_combined_rating(participant)
    await session.commit()
    invalidate_profiles_cache(from_user_id, to_user_id)
    return is_match


async def add_skip(session: AsyncSession, from_user_id: int, to_user_id: int) -> None:
    existing = (await session.execute(select(Skip).where(Skip.from_user_id == from_user_id, Skip.to_user_id == to_user_id))).scalar_one_or_none()
    if not existing:
        session.add(Skip(from_user_id=from_user_id, to_user_id=to_user_id))
        publish_event("skip_created", {"from_user_id": from_user_id, "to_user_id": to_user_id})
        target = await get_user(session, to_user_id)
        if target:
            target.skips_received = (target.skips_received or 0) + 1
            target.rating = calculate_combined_rating(target)
    await session.commit()
    invalidate_profiles_cache(from_user_id, to_user_id)


async def add_user_photo(session: AsyncSession, user_id: int, object_name: str) -> User | None:
    user = await get_user(session, user_id)
    if not user:
        return None
    photos = list(user.photos or [])
    photos.append(object_name)
    user.photos = photos
    user.rating = calculate_combined_rating(user)
    await session.commit()
    await session.refresh(user)
    invalidate_profiles_cache(user_id)
    return user


async def recalculate_all_ratings(session: AsyncSession) -> int:
    result = await session.execute(select(User))
    users = result.scalars().all()
    for user in users:
        user.rating = calculate_combined_rating(user)
    await session.commit()
    cache_delete(*cache_keys("profiles:*"))
    return len(users)
