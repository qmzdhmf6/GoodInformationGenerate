"""
跨模态搜索 API 端点

支持:
- 以图搜商品 (image → similar products)
- 以文搜商品 (text → similar products)
- 图文联合搜索 (image + text → fused retrieval)
"""

import logging
from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_db,
    get_clip_encoder,
    get_vector_store,
    get_rag_retriever,
)
from app.models.orm import UploadedImage
from app.models.schemas import SearchRequest, SearchResponse, SimilarProductResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/search", tags=["跨模态搜索"])


# ── 端点 ──────────────────────────────────────────────────

@router.post("/similar", response_model=SearchResponse)
async def search_similar(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    跨模态相似商品搜索。

    - 仅 image_id: 以图搜图
    - 仅 query_text: 以文搜图
    - 两者都提供: 图文联合检索
    """
    retriever = get_rag_retriever()

    # 加载图片（如果有）
    image = None
    if request.image_id:
        result = await db.execute(
            select(UploadedImage).where(UploadedImage.id == request.image_id)
        )
        img_record = result.scalar_one_or_none()
        if not img_record:
            raise HTTPException(status_code=404, detail="图片不存在")
        image = Image.open(img_record.storage_path).convert("RGB")

    # 执行检索
    if image and request.query_text:
        results = await retriever.retrieve_by_both(
            image=image,
            text=request.query_text,
            top_k=request.top_k,
            image_weight=request.fusion_weight,
        )
        query_type = "cross-modal"
    elif image:
        results = await retriever.retrieve_by_image(
            image=image,
            top_k=request.top_k,
            category_filter=request.category_filter,
        )
        query_type = "image"
    elif request.query_text:
        results = await retriever.retrieve_by_text(
            query_text=request.query_text,
            top_k=request.top_k,
        )
        query_type = "text"
    else:
        raise HTTPException(status_code=400, detail="请提供 image_id 或 query_text")

    return SearchResponse(
        query_type=query_type,
        results=[
            SimilarProductResponse(
                id=p.doc_id,
                sql_id=p.sql_id,
                title=p.title,
                category=p.category,
                brand=p.brand,
                similarity_score=p.similarity_score,
                image_path=p.image_path,
                source=getattr(p, 'source', 'seed'),
            )
            for p in results
        ],
        total_in_collection=get_vector_store().count(),
    )


@router.get("/embedding/{image_id}")
async def get_image_embedding(
    image_id: int,
    db: AsyncSession = Depends(get_db),
):
    """获取已上传图片的 512 维嵌入向量（调试用）。"""
    result = await db.execute(
        select(UploadedImage).where(UploadedImage.id == image_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="图片不存在")

    encoder = get_clip_encoder()
    image = Image.open(record.storage_path).convert("RGB")
    embedding = encoder.encode_image(image)

    return {
        "image_id": image_id,
        "embedding_dim": len(embedding),
        "embedding_sample": embedding[:10].tolist(),  # 前10维预览
        "l2_norm": float(sum(embedding ** 2) ** 0.5),
    }


@router.get("/stats")
async def search_stats():
    """获取向量存储统计信息。"""
    store = get_vector_store()
    return store.get_collection_stats()
