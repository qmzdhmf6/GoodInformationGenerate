"""
知识库管理 API
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_db,
    get_clip_encoder,
    get_vector_store,
)
from app.models.orm import ProductKnowledgeBase
from app.services.kb_service import KnowledgeBaseService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/kb", tags=["知识库"])


# ── 端点 ──────────────────────────────────────────────────

@router.post("/seed")
async def seed_knowledge_base(
    force: bool = Query(default=False, description="是否强制重新生成"),
    db: AsyncSession = Depends(get_db),
):
    """
    一键注入 30 条种子 demo 数据（Pillow 合成图片）。

    仅用于本地演示和测试。正式环境请使用 POST /kb/import 从外部数据源导入。
    """
    encoder = get_clip_encoder()
    store = get_vector_store()
    service = KnowledgeBaseService(db, encoder, store)

    try:
        result = await service.seed_knowledge_base(force=force)
        return {"ok": True, **result}
    except Exception as e:
        logger.exception("种子数据生成失败")
        raise HTTPException(status_code=500, detail=str(e))


# ── 批量导入（从外部产品目录）──────────────────────────────

class ImportProduct(BaseModel):
    """单条导入产品"""
    title: str = Field(..., min_length=1, max_length=200)
    category: str = Field(..., min_length=1, max_length=100)
    brand: str = ""
    keywords: list[str] = []
    attributes: dict = {}
    image_path: str = ""  # 本地图片路径，为空则用标题文本编码


class ImportRequest(BaseModel):
    """批量导入请求"""
    products: list[ImportProduct] = Field(..., min_length=1, max_length=500)
    source: str = "import"
    dedup_threshold: float = Field(
        default=0.85, ge=0.0, le=1.0,
        description="去重阈值：最相似商品相似度超过此值则跳过（0=全入库，1=全跳过）",
    )


@router.post("/import")
async def import_products(
    request: ImportRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    批量导入产品到知识库（带去重）。

    模拟从 ERP / 电商平台 / CSV 导入的真实场景。
    入库前先检索 KB 中最相似的商品：
    - 相似度 > dedup_threshold → 库里已有类似参考，跳过
    - 相似度 ≤ dedup_threshold → "新面孔"，值得入库

    这样 KB 只保留有代表性的商品，不会无限膨胀。
    """
    encoder = get_clip_encoder()
    store = get_vector_store()
    service = KnowledgeBaseService(db, encoder, store)

    try:
        result = await service.import_products(
            products=[p.model_dump() for p in request.products],
            source=request.source,
            dedup_threshold=request.dedup_threshold,
        )
        return {"ok": True, **result}
    except Exception as e:
        logger.exception("批量导入失败")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entries")
async def list_entries(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category: str | None = Query(default=None),
    source: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """分页查询知识库条目。"""
    query = select(ProductKnowledgeBase)
    if category:
        query = query.where(ProductKnowledgeBase.category == category)
    if source:
        query = query.where(ProductKnowledgeBase.source == source)

    # 总数
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    # 分页
    offset = (page - 1) * page_size
    query = query.order_by(ProductKnowledgeBase.id.desc()).offset(offset).limit(page_size)
    result = await db.execute(query)
    entries = result.scalars().all()

    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [
            {
                "id": e.id,
                "title": e.title,
                "category": e.category,
                "brand": e.brand,
                "keywords": e.keywords,
                "attributes": e.attributes,
                "image_path": e.image_path,
                "source": e.source,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in entries
        ],
    }


@router.get("/stats")
async def kb_stats(db: AsyncSession = Depends(get_db)):
    """知识库统计信息。"""
    total = (await db.execute(
        select(func.count()).select_from(ProductKnowledgeBase)
    )).scalar() or 0

    # 按类目统计
    cat_result = await db.execute(
        select(ProductKnowledgeBase.category, func.count())
        .group_by(ProductKnowledgeBase.category)
    )
    categories = {row[0]: row[1] for row in cat_result.all()}

    # ChromaDB 统计
    store = get_vector_store()

    return {
        "total_sql": total,
        "total_chroma": store.count(),
        "categories": categories,
        "collection_name": store.collection_name,
    }


@router.delete("/entries/{entry_id}")
async def delete_entry(entry_id: int, db: AsyncSession = Depends(get_db)):
    """删除知识库条目（同时删除 ChromaDB 中的嵌入）。"""
    result = await db.execute(
        select(ProductKnowledgeBase).where(ProductKnowledgeBase.id == entry_id)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="条目不存在")

    # 删除 ChromaDB
    if entry.embedding_id:
        get_vector_store().delete_by_id(entry.embedding_id)

    await db.delete(entry)
    await db.commit()
    return {"ok": True}
