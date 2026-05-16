from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text
from config import DATABASE_URL

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if DATABASE_URL.startswith("sqlite"):
            result = await conn.execute(text("PRAGMA table_info(users)"))
            existing_columns = {row[1] for row in result.fetchall()}
            columns = {
                "primary_rating": "FLOAT DEFAULT 50.0",
                "behavioral_rating": "FLOAT DEFAULT 50.0",
                "skips_received": "INTEGER DEFAULT 0",
                "dialogs_started": "INTEGER DEFAULT 0",
                "referrals_count": "INTEGER DEFAULT 0",
                "preferred_gender": "VARCHAR(20)",
                "preferred_city": "VARCHAR(100)",
                "min_age": "INTEGER",
                "max_age": "INTEGER",
                "last_active_at": "DATETIME",
            }
            for column_name, column_type in columns.items():
                if column_name not in existing_columns:
                    await conn.execute(text(f"ALTER TABLE users ADD COLUMN {column_name} {column_type}"))
    print("✅ SQLite база данных успешно инициализирована")