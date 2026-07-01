"""
FastAPI 应用入口 — 智能商品标题生成（多模态版）

启动方式:
    cd backend
    uvicorn app.main:app --reload --port 8000
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.middleware import RateLimitMiddleware, RequestIDMiddleware

logger = logging.getLogger(__name__)


# ── Lifespan ────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(application: FastAPI):
    """应用生命周期：启动时初始化资源，关闭时清理。"""
    settings = get_settings()

    # 确保运行时目录存在
    for dir_path in [settings.DATA_DIR, settings.UPLOAD_DIR,
                     settings.CHROMA_DIR, settings.SEED_DIR]:
        Path(dir_path).mkdir(parents=True, exist_ok=True)

    # 初始化数据库表
    from app.models.database import engine
    from app.models.orm import Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    logger.info("=" * 60)
    logger.info("🚀 智能商品标题生成服务 启动中...")
    logger.info("   CLIP Model: %s", settings.clip_model_name)
    logger.info("   LLM Provider: %s", settings.llm_provider)
    logger.info("   ChromaDB: %s", settings.CHROMA_DIR)
    logger.info("   Upload Dir: %s", settings.UPLOAD_DIR)
    logger.info("=" * 60)

    # 预热全局单例：Chinese-CLIP ~400MB 模型首次加载需 5-15 秒，
    # 在启动时提前加载，避免首个请求超时。
    from app.api.deps import get_clip_encoder, get_vector_store
    _ = get_clip_encoder()
    _ = get_vector_store()
    logger.info("✅ 核心单例预热完成 (CLIP + ChromaDB)")

    yield

    logger.info("服务关闭。")


# ── App Factory ─────────────────────────────────────────────────

def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="智能商品标题生成",
        description="多模态商品标题生成服务 — Chinese-CLIP + RAG + LLM",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 请求追踪（最先执行的中间件之一，确保所有请求都有 request_id）
    app.add_middleware(RequestIDMiddleware)

    # 限流（对 LLM 生成接口做保护）
    app.add_middleware(RateLimitMiddleware)

    # 注册路由
    from app.api.v1.router import router as v1_router
    app.include_router(v1_router, prefix="/api/v1")

    # 静态文件 (缩略图等)
    uploads_dir = str(settings.UPLOAD_DIR)
    Path(uploads_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/static/uploads", StaticFiles(directory=uploads_dir), name="uploads")

    @app.get("/")
    async def root():
        return {
            "service": "智能商品标题生成",
            "version": "0.1.0",
            "docs": "/docs",
        }

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
