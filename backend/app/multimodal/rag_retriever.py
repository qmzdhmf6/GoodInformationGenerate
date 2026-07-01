"""
多模态 RAG 检索器

实现跨模态检索增强生成（Retrieval-Augmented Generation）：
- 按图片检索相似商品（图像嵌入 → ChromaDB 搜索）
- 按文本检索相似商品（文本嵌入 → ChromaDB 搜索）
- 图文联合检索（嵌入加权融合 → ChromaDB 搜索）
- 将检索结果格式化为 LLM few-shot 提示词

注意：CLIP 编码和 ChromaDB 搜索都是 CPU/IO 密集型同步操作，
所有检索方法使用 asyncio.to_thread() 在线程池中执行，避免阻塞事件循环。
"""

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np
from PIL import Image

from app.multimodal.clip_encoder import ChineseCLIPEncoder
from app.multimodal.vector_store import VectorStore, SearchResult

logger = logging.getLogger(__name__)


@dataclass
class RetrievedProduct:
    """RAG 检索到的相似商品。"""
    doc_id: str               # ChromaDB 文档 ID
    sql_id: int               # SQLite 中的 ID
    title: str
    category: str
    brand: Optional[str]
    attributes: dict           # 视觉属性 {color, material, style}
    keywords: list[str]        # 关键词列表
    image_path: str
    similarity_score: float    # 0-1，越高越相似
    source: str = "seed"       # seed / user_feedback


class MultimodalRAGRetriever:
    """
    跨模态 RAG 检索器。

    用法:
        retriever = MultimodalRAGRetriever(encoder, vector_store)
        similar = await retriever.retrieve_by_image(product_image)
        few_shot_text = retriever.format_as_few_shot(similar)
    """

    def __init__(self, encoder: ChineseCLIPEncoder, vector_store: VectorStore):
        self.encoder = encoder
        self.vector_store = vector_store

    # ── 检索方法 ──────────────────────────────────────────

    async def retrieve_by_image(
        self,
        image: Image.Image,
        top_k: int = 5,
        category_filter: Optional[str] = None,
        similarity_threshold: float = 0.3,
    ) -> list[RetrievedProduct]:
        """
        按图片检索相似商品（核心跨模态能力）。

        流程: PIL Image → CLIP 编码 → 512维向量 → ChromaDB 搜索 → 相似商品

        Args:
            image: 商品 PIL 图片
            top_k: 返回结果数
            category_filter: 可选的类目过滤（只返回同类目商品）
            similarity_threshold: 最低相似度阈值

        Returns:
            相似商品列表，按相似度降序
        """
        embedding = await self.encoder.aencode_image(image)

        where = {"doc_type": "product_kb"}
        if category_filter:
            where = {"$and": [
                {"doc_type": "product_kb"},
                {"category": category_filter},
            ]}

        results = await self.vector_store.asearch_by_embedding(
            embedding,
            top_k=top_k,
            where_filter=where,
        )

        return self._to_retrieved_products(results, similarity_threshold)

    async def retrieve_by_text(
        self,
        query_text: str,
        top_k: int = 5,
        similarity_threshold: float = 0.3,
    ) -> list[RetrievedProduct]:
        """
        按文本检索相似商品。

        流程: 文本 → CLIP 编码 → 512维向量 → ChromaDB 搜索 → 相似商品
        （在同一嵌入空间中，文本可以直接检索到图片）
        """
        embedding = await self.encoder.aencode_text(query_text)

        where = {"doc_type": "product_kb"}
        results = await self.vector_store.asearch_by_embedding(
            embedding,
            top_k=top_k,
            where_filter=where,
        )

        return self._to_retrieved_products(results, similarity_threshold)

    async def retrieve_by_both(
        self,
        image: Image.Image,
        text: str,
        top_k: int = 5,
        image_weight: float = 0.7,
        similarity_threshold: float = 0.3,
    ) -> list[RetrievedProduct]:
        """
        图文联合检索（融合嵌入）。

        将图像嵌入和文本嵌入加权求和后搜索。
        默认 image_weight=0.7 表示图像优先（视觉相似为主）。

        这体现了多模态融合：两个模态的信息在嵌入空间中联合表达。
        """
        img_emb = await self.encoder.aencode_image(image)
        txt_emb = await self.encoder.aencode_text(text)

        # 加权融合 + 重新归一化
        fused = image_weight * img_emb + (1 - image_weight) * txt_emb
        fused = fused / np.linalg.norm(fused)

        where = {"doc_type": "product_kb"}
        results = await self.vector_store.asearch_by_embedding(
            fused,
            top_k=top_k,
            where_filter=where,
        )

        return self._to_retrieved_products(results, similarity_threshold)

    # ── 格式化 ────────────────────────────────────────────

    def format_as_few_shot(self, retrieved: list[RetrievedProduct]) -> str:
        """
        将检索结果格式化为 LLM few-shot 提示词。

        输出格式:
          [示例1] 视觉相似度: 0.92
          标题: iPhone 15 Pro 透明防摔手机壳
          类目: 手机壳 | 品牌: Spigen
          属性: 颜色=透明, 材质=TPU
        """
        if not retrieved:
            return "（知识库中暂无相似商品参考）"

        lines = []
        for i, p in enumerate(retrieved, 1):
            source_tag = "⭐用户反馈" if p.source == "user_feedback" else "系统参考"
            lines.append(
                f"[示例{i}] {source_tag} | 视觉相似度: {p.similarity_score:.2f}\n"
                f"标题: {p.title}\n"
                f"类目: {p.category} | 品牌: {p.brand or '未知'}\n"
                f"属性: {self._format_attributes(p.attributes)}"
            )

        return "\n\n".join(lines)

    # ── Helpers ────────────────────────────────────────────

    def _to_retrieved_products(
        self,
        results: list[SearchResult],
        threshold: float,
    ) -> list[RetrievedProduct]:
        """将 SearchResult 列表转换为 RetrievedProduct 列表。"""
        products = []
        for r in results:
            if r.similarity < threshold:
                continue

            meta = r.metadata
            # 安全地解析 JSON 字段
            import json
            try:
                attributes = json.loads(meta.get("attributes_json", "{}"))
            except (json.JSONDecodeError, TypeError):
                attributes = {}
            try:
                keywords = json.loads(meta.get("keywords_json", "[]"))
            except (json.JSONDecodeError, TypeError):
                keywords = []

            products.append(RetrievedProduct(
                doc_id=r.id,
                sql_id=int(meta.get("sql_id", 0)),
                title=meta.get("title", ""),
                category=meta.get("category", ""),
                brand=meta.get("brand"),
                attributes=attributes,
                keywords=keywords,
                image_path=meta.get("image_path", ""),
                source=meta.get("source", "seed"),
                similarity_score=round(r.similarity, 4),
            ))

        return products

    @staticmethod
    def _format_attributes(attrs: dict) -> str:
        """格式化属性字典。"""
        if not attrs:
            return "无"
        parts = []
        for k, v in attrs.items():
            if isinstance(v, list):
                parts.append(f"{k}={'/'.join(v)}")
            else:
                parts.append(f"{k}={v}")
        return ", ".join(parts)

    def __repr__(self) -> str:
        return f"MultimodalRAGRetriever(store={self.vector_store})"
