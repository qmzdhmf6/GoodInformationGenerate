"""
ChromaDB 向量存储封装

管理 product_embeddings 集合：
- 添加/批量添加嵌入（带元数据）
- 按嵌入向量搜索（ANN 近似最近邻）
- 支持元数据过滤（类目、来源等）
- 删除/统计
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    """单条向量搜索结果。"""
    id: str
    similarity: float       # 余弦相似度 0-1（1=完全相同）
    distance: float         # 余弦距离 0-2（0=完全相同）
    metadata: dict
    embedding: Optional[np.ndarray] = field(default=None, repr=False)


class VectorStore:
    """
    ChromaDB 持久化向量存储。

    用法:
        store = VectorStore(persist_dir="./data/chroma")
        store.add_embedding("img_001", embedding, {"category": "手机壳"})
        results = store.search_by_embedding(query_emb, top_k=5)
    """

    def __init__(
        self,
        persist_directory: Optional[str] = None,
        collection_name: Optional[str] = None,
    ):
        settings = get_settings()
        self.persist_directory = persist_directory or str(settings.CHROMA_DIR)
        self.collection_name = collection_name or settings.chroma_collection_name
        self.embedding_dim = settings.clip_embedding_dim

        # 初始化 ChromaDB 持久化客户端
        self.client = chromadb.PersistentClient(
            path=self.persist_directory,
            settings=ChromaSettings(anonymized_telemetry=False),
        )

        # 获取或创建集合
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

        logger.info(
            "VectorStore ready: collection='%s', dim=%d, count=%d",
            self.collection_name,
            self.embedding_dim,
            self.collection.count(),
        )

    # ── Add ──────────────────────────────────────────────────

    def add_embedding(
        self,
        doc_id: str,
        embedding: np.ndarray,
        metadata: dict,
        document: str = "",
    ) -> None:
        """
        添加单个嵌入向量。

        Args:
            doc_id: 唯一文档 ID（如 "img_123" 或 "kb_45"）
            embedding: (512,) L2归一化向量
            metadata: 结构化元数据字典
            document: 可选的文本内容
        """
        self.collection.add(
            ids=[doc_id],
            embeddings=[embedding.tolist()],
            metadatas=[metadata],
            documents=[document] if document else None,
        )

    def add_embeddings_batch(
        self,
        doc_ids: list[str],
        embeddings: np.ndarray,
        metadatas: list[dict],
        documents: Optional[list[str]] = None,
    ) -> None:
        """
        批量添加嵌入向量。

        Args:
            doc_ids: 文档 ID 列表
            embeddings: (N, 512) 嵌入矩阵
            metadatas: 元数据字典列表
            documents: 可选文本列表
        """
        self.collection.add(
            ids=doc_ids,
            embeddings=embeddings.tolist(),
            metadatas=metadatas,
            documents=documents if documents else None,
        )

    # ── Search ────────────────────────────────────────────────

    def search_by_embedding(
        self,
        query_embedding: np.ndarray,
        top_k: int = 5,
        where_filter: Optional[dict] = None,
    ) -> list[SearchResult]:
        """
        按嵌入向量搜索最相似的文档。

        Args:
            query_embedding: (512,) 查询向量（应已 L2 归一化）
            top_k: 返回结果数
            where_filter: ChromaDB 元数据过滤条件

        Returns:
            SearchResult 列表，按相似度降序排列
        """
        results = self.collection.query(
            query_embeddings=[query_embedding.tolist()],
            n_results=top_k,
            where=where_filter,
            include=["embeddings", "metadatas", "distances"],
        )

        return self._parse_results(results)

    def search_by_text(
        self,
        query_text: str,
        top_k: int = 5,
        where_filter: Optional[dict] = None,
    ) -> list[SearchResult]:
        """
        按文本搜索（使用 ChromaDB 内置的 embedding function）。

        注意：推荐使用 search_by_embedding + CLIP 文本编码器，
        以保证嵌入在同一空间中。
        """
        results = self.collection.query(
            query_texts=[query_text],
            n_results=top_k,
            where=where_filter,
            include=["embeddings", "metadatas", "distances"],
        )

        return self._parse_results(results)

    # ── CRUD ─────────────────────────────────────────────────

    def get_by_id(self, doc_id: str) -> Optional[dict]:
        """根据文档 ID 获取元数据。"""
        result = self.collection.get(ids=[doc_id], include=["metadatas", "embeddings"])
        if result["ids"]:
            return {
                "id": result["ids"][0],
                "metadata": result["metadatas"][0] if result["metadatas"] else {},
                "embedding": (
                    np.array(result["embeddings"][0])
                    if result["embeddings"]
                    else None
                ),
            }
        return None

    def delete_by_id(self, doc_id: str) -> None:
        """删除单个文档。"""
        self.collection.delete(ids=[doc_id])

    def upsert_embedding(
        self,
        doc_id: str,
        embedding: np.ndarray,
        metadata: dict,
        document: str = "",
    ) -> None:
        """
        插入或更新嵌入向量（幂等操作）。

        ChromaDB 不支持原地 update metadata，因此用 delete + add 实现 upsert。
        此方法封装了该模式，避免调用方手动管理 delete→add 序列。

        Args:
            doc_id: 唯一文档 ID
            embedding: (512,) L2归一化向量
            metadata: 结构化元数据字典
            document: 可选的文本内容
        """
        # 先尝试删除（不存在也不会报错）
        try:
            self.collection.delete(ids=[doc_id])
        except Exception:
            pass
        # 写入新数据
        self.collection.add(
            ids=[doc_id],
            embeddings=[embedding.tolist()],
            metadatas=[metadata],
            documents=[document] if document else None,
        )

    def delete_by_filter(self, where_filter: dict) -> None:
        """按元数据条件批量删除。"""
        self.collection.delete(where=where_filter)

    # ── Async Wrappers (在线程池中执行，避免阻塞事件循环) ──────

    async def asearch_by_embedding(
        self,
        query_embedding: np.ndarray,
        top_k: int = 5,
        where_filter: Optional[dict] = None,
    ) -> list[SearchResult]:
        """异步版 search_by_embedding — ChromaDB I/O 在线程池中执行。"""
        return await asyncio.to_thread(
            self.search_by_embedding, query_embedding, top_k, where_filter,
        )

    async def aadd_embedding(
        self,
        doc_id: str,
        embedding: np.ndarray,
        metadata: dict,
        document: str = "",
    ) -> None:
        """异步版 add_embedding。"""
        return await asyncio.to_thread(
            self.add_embedding, doc_id, embedding, metadata, document,
        )

    async def aupsert_embedding(
        self,
        doc_id: str,
        embedding: np.ndarray,
        metadata: dict,
        document: str = "",
    ) -> None:
        """异步版 upsert_embedding。"""
        return await asyncio.to_thread(
            self.upsert_embedding, doc_id, embedding, metadata, document,
        )

    # ── Stats ────────────────────────────────────────────────

    def count(self) -> int:
        """获取集合中的文档总数。"""
        return self.collection.count()

    def get_collection_stats(self) -> dict:
        """获取集合统计信息。"""
        return {
            "name": self.collection_name,
            "count": self.collection.count(),
            "dimension": self.embedding_dim,
            "metadata": self.collection.metadata,
        }

    # ── Helpers ───────────────────────────────────────────────

    def _parse_results(self, results: dict) -> list[SearchResult]:
        """将 ChromaDB 原始结果转换为 SearchResult 列表。"""
        parsed = []
        if not results["ids"] or not results["ids"][0]:
            return parsed

        ids = results["ids"][0]
        distances = results["distances"][0] if results["distances"] else []
        metadatas = results["metadatas"][0] if results["metadatas"] else []
        embeddings = results.get("embeddings", [None])[0] if results.get("embeddings") else []

        for i, doc_id in enumerate(ids):
            distance = distances[i] if i < len(distances) else 0.0
            parsed.append(SearchResult(
                id=doc_id,
                similarity=1.0 - min(distance, 2.0),  # cosine: distance in [0, 2]
                distance=distance,
                metadata=metadatas[i] if i < len(metadatas) else {},
                embedding=np.array(embeddings[i]) if i < len(embeddings) and embeddings[i] is not None else None,
            ))

        return parsed

    def __repr__(self) -> str:
        return f"VectorStore(collection='{self.collection_name}', count={self.count()})"
