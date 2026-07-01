"""
标题生成 API — Vision LLM 直接输出标题+描述+标签

POST /api/v1/smart/generate
  输入: 图片ID列表 + 可选备注 + 成色/售价/运费
  流程: CLIP检索(本地) → Vision LLM(一次调用) → CLIP质量评分 → 输出
"""

import json
import logging
import uuid

import asyncio
import time

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select as sa_select

from app.config import get_settings
from app.api.deps import (
    get_db,
    get_clip_encoder,
    get_vector_store,
    get_rag_retriever,
    get_llm_gateway,
)
from app.models.orm import UploadedImage, ProductKnowledgeBase
from app.services.title_service import TitleGenerationService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/smart", tags=["智能生成"])


# ── 请求/响应模型 ──────────────────────────────────────────

class SmartGenerateRequest(BaseModel):
    image_ids: list[int] = Field(..., min_length=1, max_length=5)
    user_notes: str = Field(default="", max_length=300)
    condition: str = Field(
        default="",
        description="用户指定的成色: 全新/几乎全新/轻微使用痕迹/正常使用痕迹/有明显瑕疵",
    )
    price: str = Field(default="", max_length=50, description="用户填写的售价")
    free_shipping: bool = Field(default=False, description="是否包邮")


class SaveFeedbackRequest(BaseModel):
    """用户编辑后保存到知识库"""
    image_ids: list[int] = Field(..., min_length=1, max_length=5)
    edited_title: str = Field(..., min_length=1, max_length=200)
    edited_description: str = Field(default="", max_length=2000)
    category: str = Field(default="")
    tags: list[str] = Field(default_factory=list)


class ClaimVerification(BaseModel):
    claim: str
    verdict: str      # matched / mismatched / uncertain
    evidence: str
    confidence: float


class QualityScores(BaseModel):
    clip_match: float = 0       # CLIP 图文全局匹配度 (0-100)
    clip_label: str = ""        # 优秀匹配/良好匹配/一般/较差
    claim_health: float = 0     # 声称健康度 (0-100)
    matched_count: int = 0
    uncertain_count: int = 0
    mismatched_count: int = 0
    overall: float = 0          # 综合评分 (0-100)
    overall_label: str = ""


class SmartGenerateResponse(BaseModel):
    ok: bool = True
    title: str
    description: str
    category: str
    tags: list[str]
    specs_visible: dict
    image_summary: str
    claim_verification: list[ClaimVerification] = []
    rag_similar: list[dict]
    scores: QualityScores
    processing_time_ms: int
    cached: bool = False  # 是否命中标题缓存（视觉高度相似→直接复用KB）


# ── 端点 ──────────────────────────────────────────────────

@router.post("/generate", response_model=SmartGenerateResponse)
async def smart_generate(
    request: SmartGenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    标题生成 — Vision LLM 直接看图输出标题+描述。
    """
    try:
        service = TitleGenerationService(
            db=db,
            encoder=get_clip_encoder(),
            vector_store=get_vector_store(),
            rag_retriever=get_rag_retriever(),
            llm_gateway=get_llm_gateway(),
        )

        result = await service.generate(
            image_ids=request.image_ids,
            user_notes=request.user_notes,
            condition=request.condition,
            price=request.price,
            free_shipping=request.free_shipping,
        )

        return SmartGenerateResponse(
            title=result["title"],
            description=result["description"],
            category=result["category"],
            tags=result["tags"],
            specs_visible=result["specs_visible"],
            image_summary=result["image_summary"],
            claim_verification=result["claim_verification"],
            rag_similar=result["rag_similar"],
            scores=QualityScores(**result["scores"]),
            processing_time_ms=result["processing_time_ms"],
            cached=result.get("cached", False),
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        logger.exception("LLM 调用失败")
        raise HTTPException(status_code=502, detail=f"LLM服务调用失败: {e}")
    except Exception as e:
        logger.exception("智能生成失败")
        raise HTTPException(status_code=500, detail=f"智能生成失败: {e}")


# ═══════════════════════════════════════════════════════════════
# SSE 流式生成 — 逐 token 推送，用户秒级看到打字效果
# ═══════════════════════════════════════════════════════════════

@router.post("/generate-stream")
async def smart_generate_stream(
    request: SmartGenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    智能生成（SSE 流式）— Vision LLM 逐字推送到前端。

    事件格式:
      data: {"token": "好"}        ← 逐字输出
      data: {"token": "的"}
      ...
      data: {"type": "done", ...}  ← 完成 + 质量评分

    前端可用 EventSource 或 fetch + ReadableStream 消费。
    """
    from PIL import Image
    from app.utils.scores import clip_cosine_to_score, clip_score_label, compute_claim_health, overall_score_label
    from app.prompts.templates import DIRECT_VISION_PROMPT

    encoder = get_clip_encoder()
    store = get_vector_store()
    llm = get_llm_gateway()
    retriever = get_rag_retriever() if store.count() > 0 else None

    # ── 1. 加载图片 ──
    images = []
    for img_id in request.image_ids:
        row = await db.execute(sa_select(UploadedImage).where(UploadedImage.id == img_id))
        record = row.scalar_one_or_none()
        if record:
            images.append(Image.open(record.storage_path).convert("RGB"))

    if not images:
        raise HTTPException(status_code=400, detail="未找到可用图片")

    main_image = images[0]
    aux_images = images[1:] if len(images) > 1 else None

    # ── 2. CLIP + RAG + 缓存检查（并行启动）──
    settings = get_settings()
    cache_enabled = settings.title_cache_enabled
    cache_threshold = settings.title_cache_similarity_threshold

    clip_embedding = await encoder.aencode_image(main_image)

    async def do_rag_and_cache_check():
        if not retriever:
            return "暂无相似参考", [], None
        r = await retriever.retrieve_by_image(main_image, top_k=5)
        rag_products = [
            {"title": x.title, "category": x.category, "similarity": round(x.similarity_score, 3), "source": x.source}
            for x in r
        ]
        cache_hit = None
        if cache_enabled and r and r[0].similarity_score > cache_threshold:
            cache_hit = {
                "title": r[0].title,
                "category": r[0].category,
                "tags": r[0].keywords,
                "specs_visible": r[0].attributes,
                "source": r[0].source,
                "similarity": round(r[0].similarity_score, 4),
            }
        return retriever.format_as_few_shot(r), rag_products, cache_hit

    rag_task = asyncio.create_task(do_rag_and_cache_check())

    # ── 构建 prompt ──
    seller_info_parts = []
    if request.user_notes:
        seller_info_parts.append(f"卖家备注: {request.user_notes}")
    if request.condition:
        seller_info_parts.append(f"商品成色（卖家提供）: {request.condition}")
    else:
        seller_info_parts.append("卖家未指定成色，标题中【禁止】编造成色（如'几乎全新''九成新'等），直接跳过成色描述。")
    if request.price:
        shipping_note = "（包邮）" if request.free_shipping else "（不包邮）"
        seller_info_parts.append(f"售价（卖家提供）: {request.price} {shipping_note}")
    elif request.free_shipping:
        seller_info_parts.append("运费: 包邮")
    seller_info = "\n".join(seller_info_parts)

    rag_text, rag_products, cache_hit = await rag_task

    # ── 3. 缓存命中 → 直接返回，跳过LLM调用 ──
    if cache_hit:
        async def cached_event_stream():
            elapsed_ms = int((time.monotonic() - time.monotonic()) * 1000)  # will be ~0
            start = time.monotonic()
            yield f"data: {json.dumps({'token': '🎯 缓存命中！知识库中已有视觉高度相似商品，直接复用标题。'}, ensure_ascii=False)}\n\n"
            elapsed_ms = int((time.monotonic() - start) * 1000)
            yield f"data: {json.dumps({
                'type': 'done',
                'title': cache_hit['title'],
                'description': '',
                'category': cache_hit['category'],
                'tags': cache_hit['tags'],
                'specs_visible': cache_hit['specs_visible'],
                'image_summary': f"缓存命中 — 知识库中存在视觉高度相似商品（相似度{cache_hit['similarity']:.2%}）",
                'claim_verification': [],
                'rag_similar': rag_products,
                'scores': {
                    'clip_match': round(cache_hit['similarity'] * 100, 1),
                    'clip_label': '缓存命中',
                    'desc_match': 0,
                    'desc_label': '缓存命中',
                    'claim_health': 100.0,
                    'matched_count': 0,
                    'uncertain_count': 0,
                    'mismatched_count': 0,
                    'overall': round(cache_hit['similarity'] * 100, 1),
                    'overall_label': '缓存命中',
                },
                'processing_time_ms': elapsed_ms,
                'cached': True,
            }, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            cached_event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    prompt = DIRECT_VISION_PROMPT.format(rag_context=rag_text, seller_info=seller_info)

    # ── 4. 异步生成器：流式输出 token + 最终结果 ──
    async def event_stream():
        full_text = ""
        start = time.monotonic()

        try:
            # Phase 1: 流式输出 LLM token
            async for token in llm.vision_analyze_stream(
                image=main_image, prompt=prompt,
                system="你直接看着商品图片生成标题和描述。返回JSON。",
                aux_images=aux_images,
            ):
                full_text += token
                yield f"data: {json.dumps({'token': token})}\n\n"

            # Phase 2: 解析 + 评分
            try:
                data = json.loads(full_text)
            except json.JSONDecodeError:
                s = full_text.find("{")
                e = full_text.rfind("}") + 1
                data = json.loads(full_text[s:e]) if s >= 0 and e > s else {"title": full_text}

            title = data.get("title", "")
            claims = data.get("claim_verification", [])

            title_emb = await encoder.aencode_text(title)
            cosine_sim = float(np.dot(title_emb, clip_embedding))
            clip_match = clip_cosine_to_score(cosine_sim)

            # 描述匹配度
            desc_text = data.get("description", "")[:200] or title
            desc_emb = await encoder.aencode_text(desc_text)
            desc_cosine = float(np.dot(desc_emb, clip_embedding))
            desc_match = clip_cosine_to_score(desc_cosine)

            health = compute_claim_health(claims)
            overall = round(0.3 * clip_match + 0.3 * desc_match + 0.4 * health["claim_health"], 1)

            elapsed_ms = int((time.monotonic() - start) * 1000)

            yield f"data: {json.dumps({
                'type': 'done',
                'title': title,
                'description': data.get('description', ''),
                'category': data.get('category', ''),
                'tags': data.get('tags', []),
                'specs_visible': data.get('specs_visible', {}),
                'image_summary': data.get('image_summary', ''),
                'claim_verification': claims,
                'rag_similar': rag_products,
                'scores': {
                    'clip_match': clip_match,
                    'clip_label': clip_score_label(cosine_sim),
                    'desc_match': desc_match,
                    'desc_label': clip_score_label(desc_cosine),
                    'claim_health': health['claim_health'],
                    'matched_count': health['matched'],
                    'uncertain_count': health['uncertain'],
                    'mismatched_count': health['mismatched'],
                    'overall': overall,
                    'overall_label': overall_score_label(overall),
                },
                'processing_time_ms': elapsed_ms,
                'cached': False,
            }, ensure_ascii=False)}\n\n"

        except Exception as e:
            logger.exception("SSE 流式生成中断")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁用 nginx 缓冲
        },
    )


# ═══════════════════════════════════════════════════════════════
# 反馈闭环 — 用户编辑后保存到知识库
# ═══════════════════════════════════════════════════════════════

@router.post("/save")
async def save_feedback(
    request: SaveFeedbackRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    将用户编辑后的标题+描述保存到知识库。

    图片 + 编辑后的标题 → CLIP编码 → ChromaDB索引 + SQLite存储
    来源标记为 "user_feedback"，后续RAG检索会优先使用。
    """
    from PIL import Image

    encoder = get_clip_encoder()
    store = get_vector_store()

    saved = 0
    duplicates = 0
    dedup_threshold = 0.85  # 与已有商品太相似则不入库

    for img_id in request.image_ids:
        result = await db.execute(
            sa_select(UploadedImage).where(UploadedImage.id == img_id)
        )
        record = result.scalar_one_or_none()
        if not record:
            continue

        # 1. CLIP 编码图片
        try:
            pil_img = Image.open(record.storage_path).convert("RGB")
            embedding = encoder.encode_image(pil_img)
        except Exception:
            continue

        # 2. 去重检查 — 视觉 + 标题双维度
        if store.count() > 0:
            # 2a. 视觉去重：图搜图
            existing_visual = store.search_by_embedding(
                embedding, top_k=1,
                where_filter={"doc_type": "product_kb"},
            )
            visual_hit = (
                existing_visual and existing_visual[0].similarity > dedup_threshold
            )

            # 2b. 标题去重：用标题文本编码搜 ChromaDB（CLIP 共享嵌入空间）
            title_emb = encoder.encode_text(request.edited_title)
            existing_title = store.search_by_embedding(
                title_emb, top_k=1,
                where_filter={"doc_type": "product_kb"},
            )
            title_hit = (
                existing_title
                and existing_title[0].similarity > dedup_threshold
            )

            if visual_hit or title_hit:
                hit = existing_visual[0] if visual_hit else existing_title[0]
                reason = "视觉" if visual_hit else "标题"
                logger.info(
                    "save_feedback 去重跳过(%s): 已有相似(%.2f) '%s'",
                    reason,
                    hit.similarity,
                    hit.metadata.get("title", "")[:40],
                )
                duplicates += 1
                continue

        # 3. 是新品 — 写入 ChromaDB
        doc_id = f"kb_user_{uuid.uuid4().hex[:12]}"
        metadata = {
            "doc_type": "product_kb",
            "sql_id": 0,
            "title": request.edited_title,
            "category": request.category or "未分类",
            "brand": "",
            "attributes_json": "{}",
            "keywords_json": json.dumps(request.tags, ensure_ascii=False),
            "image_path": record.storage_path,
            "source": "user_feedback",
        }
        store.add_embedding(doc_id=doc_id, embedding=embedding, metadata=metadata)

        # 3. 写入 SQLite
        kb_entry = ProductKnowledgeBase(
            title=request.edited_title,
            category=request.category or "未分类",
            brand="",
            keywords_json=json.dumps(request.tags, ensure_ascii=False),
            attributes_json="{}",
            image_path=record.storage_path,
            embedding_id=doc_id,
            source="user_feedback",
        )
        db.add(kb_entry)
        await db.flush()

        # 4. 更新 ChromaDB 中的 sql_id
        metadata["sql_id"] = kb_entry.id
        store.upsert_embedding(doc_id=doc_id, embedding=embedding, metadata=metadata)

        saved += 1

    await db.commit()

    return {
        "ok": True,
        "saved": saved,
        "duplicates": duplicates,
        "kb_total": store.count(),
        "message": (
            f"已保存 {saved} 条到知识库"
            + (f"，{duplicates} 条因已有相似商品跳过" if duplicates else "")
            + "，下次生成时会作为参考"
        ),
    }
