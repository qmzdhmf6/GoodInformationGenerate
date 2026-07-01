"""
API 端点测试 — 健康检查和无依赖端点

使用 httpx.AsyncClient + ASGITransport 直接调用 FastAPI 应用。
"""

import pytest


@pytest.mark.asyncio
async def test_health_endpoint(async_client):
    """GET /health → 200 + status=ok"""
    response = await async_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_root_endpoint(async_client):
    """GET / → 200 + 服务信息"""
    response = await async_client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "智能商品标题生成"
    assert "version" in data
    assert "docs" in data


@pytest.mark.asyncio
async def test_ping_endpoint(async_client):
    """GET /api/v1/ping → 200 + pong"""
    response = await async_client.get("/api/v1/ping")
    assert response.status_code == 200
    data = response.json()
    assert data["pong"] == "v1 ready"


@pytest.mark.asyncio
async def test_health_content_type(async_client):
    """健康检查返回 JSON Content-Type。"""
    response = await async_client.get("/health")
    assert response.status_code == 200
    assert "application/json" in response.headers["content-type"]


@pytest.mark.asyncio
async def test_nonexistent_route(async_client):
    """不存在的路径 → 404。"""
    response = await async_client.get("/api/v1/nonexistent-endpoint")
    assert response.status_code == 404
