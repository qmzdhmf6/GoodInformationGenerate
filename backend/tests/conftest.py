"""
pytest 共享 fixtures 和配置

提供:
- FastAPI TestClient（异步 + 同步）
- 测试数据库会话
- 通用测试数据
"""

import pytest
import sys
from pathlib import Path

# 确保 backend 目录在 sys.path 中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.fixture
async def async_client() -> AsyncClient:
    """创建 httpx AsyncClient，通过 ASGI transport 直接调用 FastAPI 应用。

    使用 ASGITransport 而非 TestClient，支持真正的 async/await，
    避免在异步测试中混用同步 TestClient。
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
