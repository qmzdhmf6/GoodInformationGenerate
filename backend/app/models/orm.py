"""
SQLAlchemy ORM 模型

表:
- uploaded_images: 上传的图片
- product_knowledge_base: 知识库条目（RAG 检索源）
"""

import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Text, Integer, DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# ── Uploaded Images ───────────────────────────────────────────

class UploadedImage(Base):
    __tablename__ = "uploaded_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    view_type: Mapped[str] = mapped_column(Text, nullable=False, default="main")
    product_group_id: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def __repr__(self):
        return f"<UploadedImage(id={self.id}, file='{self.filename}', view='{self.view_type}')>"


# ── Product Knowledge Base ────────────────────────────────────

class ProductKnowledgeBase(Base):
    __tablename__ = "product_knowledge_base"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    keywords_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    attributes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON object
    image_path: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_id: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="seed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    @property
    def keywords(self) -> list[str]:
        return json.loads(self.keywords_json) if self.keywords_json else []

    @property
    def attributes(self) -> dict:
        return json.loads(self.attributes_json) if self.attributes_json else {}

    def __repr__(self):
        return f"<ProductKB(id={self.id}, title='{self.title[:30]}...', cat='{self.category}')>"