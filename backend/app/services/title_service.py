"""
标题生成服务 — Vision LLM 一步到位流水线

流程（3阶段，~10s）：
1. 图片加载 + CLIP 编码 + RAG 检索
2. Vision LLM 直接看图 → 标题 + 描述 + 声称自核查
3. CLIP 图文匹配度 + 声称健康度 → 综合评分
"""

import asyncio
import json
import logging
import time
from typing import Optional

import numpy as np
from PIL import Image
from sqlalchemy import select as sa_select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.llm.gateway import LLMGateway
from app.models.orm import UploadedImage
from app.multimodal.clip_encoder import ChineseCLIPEncoder
from app.multimodal.rag_retriever import MultimodalRAGRetriever
from app.multimodal.vector_store import VectorStore
from app.prompts.templates import DIRECT_VISION_PROMPT
from app.utils.scores import (
    clip_cosine_to_score,
    clip_score_label,
    compute_claim_health,
    overall_score_label,
)

logger = logging.getLogger(__name__)


class TitleGenerationService:
    """
    多模态标题生成服务。

    每次调用 generate() 执行完整的 Vision LLM 流水线。
    """

    def __init__(
        self,
        db: AsyncSession,
        encoder: ChineseCLIPEncoder,
        vector_store: VectorStore,
        rag_retriever: MultimodalRAGRetriever,
        llm_gateway: LLMGateway,
    ):
        self.db = db
        self.encoder = encoder
        self.vector_store = vector_store
        self.rag_retriever = rag_retriever
        self.llm = llm_gateway
        self.settings = get_settings()

    async def generate(
        self,
        image_ids: list[int],
        user_notes: str = "",
        condition: str = "",
        price: str = "",
        free_shipping: bool = False,
    ) -> dict:
        """
        Vision LLM 直接看图 → 标题 + 描述 + 自核查。

        流程（~10s）：
        1. 图片加载 + CLIP 编码 + RAG 检索
        2. Vision LLM 一步到位
        3. CLIP 图文匹配度 + 声称健康度 → 综合评分

        Args:
            image_ids: 已上传的图片 ID 列表
            user_notes: 卖家备注
            condition: 用户指定的成色
            price: 用户填写的售价
            free_shipping: 是否包邮
        """
        start_time = time.monotonic()

        # ── 1. 加载图片 + CLIP 编码 ──
        images = []
        for img_id in image_ids:
            result = await self.db.execute(
                sa_select(UploadedImage).where(UploadedImage.id == img_id)
            )
            record = result.scalar_one_or_none()
            if record:
                images.append(Image.open(record.storage_path).convert("RGB"))

        if not images:
            raise ValueError("未找到可用图片")

        main_image = images[0]
        aux_images = images[1:] if len(images) > 1 else None
        clip_embedding = await self.encoder.aencode_image(main_image)

        # ── 2. RAG 检索（与缓存检查并行）──
        has_kb = self.vector_store.count() > 0
        cache_enabled = self.settings.title_cache_enabled
        cache_threshold = self.settings.title_cache_similarity_threshold

        async def do_rag_and_cache_check():
            if not has_kb:
                return "暂无相似参考", [], None  # rag_text, rag_products, cache_hit

            r = await self.rag_retriever.retrieve_by_image(main_image, top_k=5)
            rag_products = [
                {"title": x.title, "category": x.category,
                 "similarity": round(x.similarity_score, 3),
                 "source": x.source}
                for x in r
            ]

            # 缓存检查：top-1 视觉相似度极高 → 直接复用KB标题
            cache_hit = None
            if cache_enabled and r and r[0].similarity_score > cache_threshold:
                cache_hit = {
                    "title": r[0].title,
                    "description": "",  # KB无描述，由后续逻辑填充
                    "category": r[0].category,
                    "tags": r[0].keywords,
                    "specs_visible": r[0].attributes,
                    "claim_verification": [],
                    "source": r[0].source,
                    "similarity": round(r[0].similarity_score, 4),
                }

            return self.rag_retriever.format_as_few_shot(r), rag_products, cache_hit

        rag_task = asyncio.create_task(do_rag_and_cache_check())

        # ── 3. 检查缓存命中 ──
        rag_text, rag_products, cache_hit = await rag_task

        if cache_hit:
            elapsed_ms = int((time.monotonic() - start_time) * 1000)
            # 缓存命中时使用占位评分（视觉100%匹配）
            logger.info("🎯 标题缓存命中! similarity=%.4f, title='%s', latency=%dms",
                        cache_hit["similarity"], cache_hit["title"][:40], elapsed_ms)

            return {
                "title": cache_hit["title"],
                "description": cache_hit["description"],
                "category": cache_hit["category"],
                "tags": cache_hit["tags"],
                "specs_visible": cache_hit["specs_visible"],
                "image_summary": f"缓存命中 — 知识库中存在视觉高度相似商品（相似度{cache_hit['similarity']:.2%}）",
                "claim_verification": [],
                "rag_similar": rag_products,
                "cached": True,
                "scores": {
                    "clip_match": round(cache_hit["similarity"] * 100, 1),
                    "clip_label": "缓存命中",
                    "desc_match": 0,
                    "desc_label": "缓存命中",
                    "claim_health": 100.0,
                    "matched_count": 0,
                    "uncertain_count": 0,
                    "mismatched_count": 0,
                    "overall": round(cache_hit["similarity"] * 100, 1),
                    "overall_label": "缓存命中",
                },
                "processing_time_ms": elapsed_ms,
            }

        # ── 4. Vision LLM 一步到位 ──
        # 构建用户提供的商品信息（不做AI猜测）
        seller_info_parts = []
        if user_notes:
            seller_info_parts.append(f"卖家备注: {user_notes}")
        if condition:
            seller_info_parts.append(f"商品成色（卖家提供）: {condition}")
        else:
            seller_info_parts.append("卖家未指定成色，标题中【禁止】编造成色（如'几乎全新''九成新'等），直接跳过成色描述。")
        if price:
            shipping_note = "（包邮）" if free_shipping else "（不包邮）"
            seller_info_parts.append(f"售价（卖家提供）: {price} {shipping_note}")
        elif free_shipping:
            seller_info_parts.append("运费: 包邮")
        seller_info = "\n".join(seller_info_parts)

        prompt = DIRECT_VISION_PROMPT.format(
            rag_context=rag_text,
            seller_info=seller_info,
        )

        raw = await self.llm.vision_analyze(
            image=main_image,
            prompt=prompt,
            system="你直接看着商品图片生成标题和描述。返回JSON。",
            aux_images=aux_images,
        )

        # ── 4. 解析 LLM 输出 ──
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            s = raw.find("{")
            e = raw.rfind("}") + 1
            data = json.loads(raw[s:e]) if s >= 0 and e > s else {"title": raw}

        # ── 5. 多维度质量评分 ──
        title = data.get("title", "")
        description = data.get("description", "")
        claims = data.get("claim_verification", [])

        # CLIP 标题匹配度
        title_emb = await self.encoder.aencode_text(title)
        cosine_sim = float(np.dot(title_emb, clip_embedding))
        clip_match = clip_cosine_to_score(cosine_sim)

        # CLIP 描述匹配度（描述通常更长，取前200字编码）
        desc_text = description[:200] if description else title
        desc_emb = await self.encoder.aencode_text(desc_text)
        desc_cosine = float(np.dot(desc_emb, clip_embedding))
        desc_match = clip_cosine_to_score(desc_cosine)

        # 声称健康度
        health = compute_claim_health(claims)

        # 综合评分: 标题匹配30% + 描述匹配30% + 声称健康40%
        overall = round(0.3 * clip_match + 0.3 * desc_match + 0.4 * health["claim_health"], 1)

        elapsed_ms = int((time.monotonic() - start_time) * 1000)

        logger.info(
            "⏱ 生成耗时: %.1fs | CLIP+检索~0.5s(本地) + Vision LLM~%ds(网络)",
            elapsed_ms / 1000, (elapsed_ms - 500) / 1000,
        )

        return {
            "title": title,
            "description": description,
            "category": data.get("category", ""),
            "tags": data.get("tags", []),
            "specs_visible": data.get("specs_visible", {}),
            "image_summary": data.get("image_summary", ""),
            "claim_verification": claims,
            "rag_similar": rag_products,
            "cached": False,
            "scores": {
                "clip_match": clip_match,
                "clip_label": clip_score_label(cosine_sim),
                "desc_match": desc_match,
                "desc_label": clip_score_label(desc_cosine),
                "claim_health": health["claim_health"],
                "matched_count": health["matched"],
                "uncertain_count": health["uncertain"],
                "mismatched_count": health["mismatched"],
                "overall": overall,
                "overall_label": overall_score_label(overall),
            },
            "processing_time_ms": elapsed_ms,
        }
