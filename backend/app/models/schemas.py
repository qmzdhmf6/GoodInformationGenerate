"""
Pydantic 请求/响应模型
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


# ── Image ─────────────────────────────────────────────────────

class ImageUploadResponse(BaseModel):
    id: int
    filename: str
    view_type: str
    product_group_id: str
    width: Optional[int] = None
    height: Optional[int] = None
    file_size_bytes: Optional[int] = None
    thumbnail_url: Optional[str] = None
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ImageDetailResponse(BaseModel):
    id: int
    filename: str
    view_type: str
    product_group_id: str
    width: Optional[int] = None
    height: Optional[int] = None
    file_size_bytes: Optional[int] = None
    embedding_id: Optional[str] = None
    thumbnail_url: Optional[str] = None
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ── Search ────────────────────────────────────────────────────

class SearchRequest(BaseModel):
    image_id: Optional[int] = None
    query_text: Optional[str] = None
    top_k: int = 5
    category_filter: Optional[str] = None
    fusion_weight: float = 0.7  # image weight when both modalities used


class SimilarProductResponse(BaseModel):
    id: str
    sql_id: int
    title: str
    category: str
    brand: Optional[str] = None
    similarity_score: float
    image_path: Optional[str] = None
    source: str = "seed"  # seed / user_feedback


class SearchResponse(BaseModel):
    query_type: str  # "image" | "text" | "cross-modal"
    results: list[SimilarProductResponse]
    total_in_collection: int


# ── Common ────────────────────────────────────────────────────

class APIResponse(BaseModel):
    ok: bool = True
    message: str = ""
    data: Optional[dict] = None
