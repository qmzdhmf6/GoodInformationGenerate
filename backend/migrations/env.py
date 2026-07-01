"""
Alembic 迁移环境配置

- 离线模式: 生成原始 SQL（用于审查/手动执行）
- 在线模式: 直接对数据库执行 DDL

注意: 应用使用异步 SQLAlchemy (sqlite+aiosqlite)，
但 Alembic DDL 是同步操作，此处使用同步 sqlite 驱动。
"""

import sys
from pathlib import Path
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from alembic import context

# ── 确保项目路径可导入 ────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.orm import Base                        # noqa: E402
import app.models.orm                                  # noqa: E402 (ensure all models loaded)

# ── Alembic Config ─────────────────────────────────────────
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 自动生成迁移需要的元数据
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    离线模式 — 生成 SQL 脚本而非执行。

    用法: alembic upgrade head --sql > migration.sql
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """
    在线模式 — 直接对数据库执行 DDL。

    使用同步 SQLite 引擎（Alembic DDL 不支持异步）。
    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
