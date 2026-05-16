import asyncio
import logging
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from config import BOT_TOKEN
from database.base import AsyncSessionLocal, init_db
from database.crud import add_like, add_skip, add_user_photo, get_user, list_ranked_profiles, upsert_user_profile
from database.models import User
from services.metrics import bot_starts_total, likes_total, matches_total, profiles_viewed_total, registered_users_total, skips_total
from services.s3_storage import upload_photo

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class Registration(StatesGroup):
    age = State()
    gender = State()
    city = State()
    bio = State()


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="View profiles", callback_data="next_profile")],
        [InlineKeyboardButton(text="My profile", callback_data="my_profile")],
        [InlineKeyboardButton(text="Edit profile", callback_data="edit_profile")],
    ])


@dp.message(Command("start"))
async def start_handler(message: Message):
    bot_starts_total.inc()
    logger.info("start command", extra={"telegram_id": message.from_user.id})
    async with AsyncSessionLocal() as session:
        user = await get_user(session, message.from_user.id)

    if user:
        await message.answer("HeartLinkBot main menu", reply_markup=main_menu())
    else:
        await message.answer(
            "Welcome to HeartLinkBot. Let's create your dating profile.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Create profile", callback_data="start_registration")]
            ]),
        )


@dp.callback_query(F.data.in_(["start_registration", "edit_profile"]))
async def start_registration(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("How old are you? Send a number.")
    await state.set_state(Registration.age)
    await callback.answer()


@dp.message(Registration.age)
async def process_age(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        return await message.answer("Send only a number.")
    age = int(message.text)
    if age < 18 or age > 100:
        return await message.answer("Age must be between 18 and 100.")
    await state.update_data(age=age)
    await message.answer("Your gender? Send male or female.")
    await state.set_state(Registration.gender)


@dp.message(Registration.gender)
async def process_gender(message: Message, state: FSMContext):
    gender = message.text.lower().strip() if message.text else ""
    if gender not in ["male", "female"]:
        return await message.answer("Send male or female.")
    await state.update_data(gender=gender)
    await message.answer("What city do you live in?")
    await state.set_state(Registration.city)


@dp.message(Registration.city)
async def process_city(message: Message, state: FSMContext):
    city = message.text.strip() if message.text else ""
    if len(city) < 2:
        return await message.answer("Send a valid city name.")
    await state.update_data(city=city)
    await message.answer("Tell about yourself in 2-3 sentences.")
    await state.set_state(Registration.bio)


@dp.message(Registration.bio)
async def process_bio(message: Message, state: FSMContext):
    bio = message.text.strip() if message.text else ""
    if len(bio) < 10:
        return await message.answer("Tell a bit more, at least 10 characters.")
    data = await state.get_data()
    async with AsyncSessionLocal() as session:
        await upsert_user_profile(session, message.from_user, data, bio)
    registered_users_total.inc()
    logger.info("profile saved", extra={"telegram_id": message.from_user.id})
    await message.answer("Profile saved. You can send photos to add them to your profile.")
    await state.clear()
    await start_handler(message)


@dp.callback_query(F.data == "my_profile")
async def my_profile(callback: CallbackQuery):
    async with AsyncSessionLocal() as session:
        user = await get_user(session, callback.from_user.id)

    if not user:
        await callback.answer()
        return await callback.message.answer("Profile not found. Use /start first.")

    text = "My profile\n\n"
    text += f"Name: {user.username or 'No username'}\n"
    text += f"Age/gender: {user.age} / {user.gender}\n"
    text += f"City: {user.city}\n"
    text += f"Rating: {user.rating:.1f}\n"
    text += f"Primary: {user.primary_rating:.1f}; Behavioral: {user.behavioral_rating:.1f}\n"
    text += f"Likes: {user.likes_received}; Skips: {user.skips_received}; Matches: {user.matches}\n\n"
    text += f"Bio: {user.bio}"
    await callback.message.answer(text)
    await callback.answer()


@dp.callback_query(F.data == "next_profile")
async def next_profile(callback: CallbackQuery):
    await show_next_profile(callback.from_user.id)
    await callback.answer()


async def show_next_profile(user_id: int):
    async with AsyncSessionLocal() as session:
        profiles = await list_ranked_profiles(session, user_id)

    if not profiles:
        await add_test_profiles()
        async with AsyncSessionLocal() as session:
            profiles = await list_ranked_profiles(session, user_id)

    if not profiles:
        return await bot.send_message(user_id, "No profiles available yet. Try later.")

    profile = random.choice(profiles)
    text = f"{profile.get('username') or 'No username'}, {profile.get('age')} y.o.\n"
    text += f"City: {profile.get('city')}\n"
    text += f"Rating: {float(profile.get('rating', 50)):.1f}\n\n"
    text += f"{(profile.get('bio') or '')[:180]}"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Like", callback_data=f"like_{profile['id']}"),
        InlineKeyboardButton(text="Skip", callback_data=f"skip_{profile['id']}"),
    ]])
    profiles_viewed_total.inc()
    logger.info("profile shown", extra={"viewer_id": user_id, "profile_id": profile["id"]})
    await bot.send_message(user_id, text, reply_markup=keyboard)


async def add_test_profiles():
    async with AsyncSessionLocal() as session:
        test_data = [
            (-1001, "Anna", 22, "female", "Moscow", "Coffee, walks and deep conversations", 82),
            (-1002, "Dmitry", 27, "male", "Saint Petersburg", "Football, travel and serious relationships", 68),
            (-1003, "Sofia", 24, "female", "Ekaterinburg", "Photographer, mountains and cats", 91),
        ]
        for user_id, name, age, gender, city, bio, rating in test_data:
            existing = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
            if not existing:
                session.add(User(id=user_id, username=name, age=age, gender=gender, city=city, bio=bio, rating=rating))
        await session.commit()


@dp.callback_query(F.data.startswith("like_"))
async def process_like(callback: CallbackQuery):
    target_id = int(callback.data.split("_", 1)[1])
    from_id = callback.from_user.id
    async with AsyncSessionLocal() as session:
        is_match = await add_like(session, from_id, target_id)
    likes_total.inc()
    logger.info("like sent", extra={"from_id": from_id, "target_id": target_id})
    await callback.message.answer("Like sent.")
    if is_match:
        matches_total.inc()
        await callback.message.answer("It's a match!")
        if target_id > 0:
            await bot.send_message(target_id, "You have a new mutual match!")
    await show_next_profile(from_id)
    await callback.answer()


@dp.callback_query(F.data.startswith("skip_"))
async def process_skip(callback: CallbackQuery):
    target_id = int(callback.data.split("_", 1)[1])
    skips_total.inc()
    logger.info("profile skipped", extra={"from_id": callback.from_user.id, "target_id": target_id})
    async with AsyncSessionLocal() as session:
        await add_skip(session, callback.from_user.id, target_id)
    await show_next_profile(callback.from_user.id)
    await callback.answer()


@dp.message(F.photo)
async def process_photo(message: Message):
    async with AsyncSessionLocal() as session:
        user = await get_user(session, message.from_user.id)
    if not user:
        return await message.answer("Create a profile with /start first.")

    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    downloaded = await bot.download_file(file.file_path)
    object_name = upload_photo(message.from_user.id, downloaded.read())
    if not object_name:
        return await message.answer("Could not save photo to S3/MinIO. Check that MinIO is running.")

    async with AsyncSessionLocal() as session:
        await add_user_photo(session, message.from_user.id, object_name)
    logger.info("photo uploaded", extra={"telegram_id": message.from_user.id, "object_name": object_name})
    await message.answer("Photo added to your profile.")


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in .env")
    await init_db()
    print("HeartLinkBot started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
