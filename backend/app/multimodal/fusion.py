"""
多视角图像融合

将同一商品的多张图片（主图、细节图、包装图）融合为统一的表示：

嵌入级融合：每视角 → CLIP编码(512) → 注意力加权 → 融合向量
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PIL import Image

from app.multimodal.clip_encoder import ChineseCLIPEncoder

logger = logging.getLogger(__name__)


@dataclass
class FusedMultiView:
    """多视角融合结果。"""
    fused_embedding: np.ndarray           # (512,) 融合向量
    per_view_embeddings: dict[str, np.ndarray]  # view_type → (512,)
    view_weights: dict[str, float]        # view_type → 注意力权重 (总和=1)
    multi_view_analysis: str              # 跨视角文本分析
    conflicts: list[dict] = field(default_factory=list)  # 视角间冲突


class MultiViewFusion:
    """
    多视角图像融合器。

    用法:
        fusion = MultiViewFusion(encoder)
        fused = fusion.fuse_embeddings(
            views=[("main", img1), ("detail", img2)],
            query_text="手机壳 防摔"
        )
    """

    def __init__(self, encoder: ChineseCLIPEncoder):
        self.encoder = encoder

    # ── 嵌入融合 ──────────────────────────────────────────

    async def fuse_embeddings(
        self,
        views: list[tuple[str, Image.Image]],
        query_text: Optional[str] = None,
        method: str = "attention",
    ) -> FusedMultiView:
        """
        融合多视角嵌入向量（异步，在线程池中执行 CLIP 编码）。

        Args:
            views: [(view_type, PIL_image), ...]
                   view_type: "main", "detail", "packaging"
            query_text: 查询文本，用于计算注意力权重
                        (如 "手机壳 防摔 超薄")
            method: "average" 等权平均 | "attention" 注意力加权

        Returns:
            FusedMultiView 对象
        """
        if not views:
            raise ValueError("至少需要一张图片")

        # 编码每个视角（在线程池中执行，避免阻塞事件循环）
        per_view_embeddings = {}
        for view_type, image in views:
            emb = await self.encoder.aencode_image(image)
            per_view_embeddings[view_type] = emb
            logger.debug("View '%s': embedding norm=%.4f", view_type, np.linalg.norm(emb))

        # 计算权重
        if method == "attention" and query_text and len(views) > 1:
            view_weights = await self._compute_attention_weights(
                per_view_embeddings, query_text
            )
        else:
            # 等权平均
            w = 1.0 / len(views)
            view_weights = {vt: w for vt, _ in views}

        # 加权融合 + L2归一化
        fused = np.zeros(self.encoder.embedding_dim, dtype=np.float32)
        for view_type, emb in per_view_embeddings.items():
            fused += view_weights.get(view_type, 0.0) * emb
        fused = fused / np.linalg.norm(fused)

        logger.info("Fused %d views: method=%s, weights=%s",
                     len(views), method,
                     {k: f"{v:.2f}" for k, v in view_weights.items()})

        return FusedMultiView(
            fused_embedding=fused,
            per_view_embeddings=per_view_embeddings,
            view_weights=view_weights,
            multi_view_analysis="",
        )

    async def fuse_simple_average(
        self,
        views: list[tuple[str, Image.Image]],
    ) -> np.ndarray:
        """等权平均融合（便捷方法）。"""
        result = await self.fuse_embeddings(views, method="average")
        return result.fused_embedding

    async def fuse_with_attention(
        self,
        views: list[tuple[str, Image.Image]],
        query_text: str,
    ) -> np.ndarray:
        """注意力加权融合（便捷方法）。"""
        result = await self.fuse_embeddings(views, query_text=query_text, method="attention")
        return result.fused_embedding

    # ── Helpers ────────────────────────────────────────────

    async def _compute_attention_weights(
        self,
        view_embeddings: dict[str, np.ndarray],
        query_text: str,
    ) -> dict[str, float]:
        """
        计算注意力权重: softmax(cosine_sim(view_embedding, query_embedding))

        思想：与用户查询最相关的视角获得更高权重。
        例如用户查"充电器 Type-C"，特写接口的细节图权重更高。
        """
        query_emb = await self.encoder.aencode_text(query_text)

        # 计算每个视角与查询的余弦相似度
        similarities = {}
        for view_type, emb in view_embeddings.items():
            sim = float(np.dot(emb, query_emb))
            similarities[view_type] = sim

        # Softmax 归一化
        exp_sims = {vt: np.exp(s) for vt, s in similarities.items()}
        total = sum(exp_sims.values())

        return {vt: e / total for vt, e in exp_sims.items()}

    @staticmethod
    def describe_view_weights(weights: dict[str, float]) -> str:
        """权重的人类可读描述。"""
        if not weights:
            return "均等"
        sorted_views = sorted(weights.items(), key=lambda x: x[1], reverse=True)
        parts = [f"{vt}({w:.0%})" for vt, w in sorted_views]
        return " > ".join(parts)
