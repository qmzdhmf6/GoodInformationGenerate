"""
SQLAlchemy 异步引擎 + 会话工厂
"""

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.config import get_settings


def get_async_engine():
    settings = get_settings()
    database_url = f"sqlite+aiosqlite:///{settings.SQLITE_PATH}"

    engine = create_async_engine(
        database_url,
        echo=False,
        connect_args={"check_same_thread": False},
    )
    return engine


engine = get_async_engine()
AsyncSessionFactory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)
