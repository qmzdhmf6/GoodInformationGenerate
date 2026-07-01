"""
FastAPI 依赖注入

提供：
- get_db: 异步数据库会话
- get_settings: 配置单例
- get_clip_encoder: Chinese-CLIP 编码器单例（全局共享，避免重复加载 ~400MB 模型）
- get_vector_store: ChromaDB 向量存储单例
- get_rag_retriever: 跨模态 RAG 检索器单例
- get_llm_gateway: LLM 网关单例
"""

import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import AsyncSessionFactory

logger = logging.getLogger(__name__)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """每个请求提供独立的数据库会话。"""
    async with AsyncSessionFactory() as session:
        try:
            yield session
        finally:
            await session.close()


# ═══════════════════════════════════════════════════════════════
# 多模态组件单例（全局共享，避免多实例浪费内存）
# ═══════════════════════════════════════════════════════════════

_clip_encoder = None
_vector_store = None
_rag_retriever = None
_llm_gateway = None


def get_clip_encoder():
    """
    Chinese-CLIP 编码器全局单例。

    模型 ~400MB，整个进程只加载一次，所有请求共享。
    """
    global _clip_encoder
    if _clip_encoder is None:
        from app.multimodal.clip_encoder import ChineseCLIPEncoder
        _clip_encoder = ChineseCLIPEncoder()
        logger.info("ChineseCLIPEncoder 单例已初始化")
    return _clip_encoder


def get_vector_store():
    """
    ChromaDB 向量存储全局单例。

    封装 product_embeddings 集合的持久化客户端。
    """
    global _vector_store
    if _vector_store is None:
        from app.multimodal.vector_store import VectorStore
        _vector_store = VectorStore()
        logger.info("VectorStore 单例已初始化")
    return _vector_store


def get_rag_retriever():
    """
    跨模态 RAG 检索器全局单例。

    依赖 CLIP 编码器和向量存储。
    """
    global _rag_retriever
    if _rag_retriever is None:
        from app.multimodal.rag_retriever import MultimodalRAGRetriever
        _rag_retriever = MultimodalRAGRetriever(
            get_clip_encoder(),
            get_vector_store(),
        )
        logger.info("MultimodalRAGRetriever 单例已初始化")
    return _rag_retriever


def get_llm_gateway():
    """
    LLM 网关全局单例。

    管理 httpx 连接池，所有请求复用以避免频繁建连。
    """
    global _llm_gateway
    if _llm_gateway is None:
        from app.llm.gateway import LLMGateway
        _llm_gateway = LLMGateway()
        logger.info("LLMGateway 单例已初始化")
    return _llm_gateway
