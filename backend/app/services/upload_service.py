"""
图片上传服务

功能:
- 接收上传文件 → 验证 → 保存 → 生成缩略图 → 创建数据库记录
- 支持多文件批量上传（按 view_type 分组）
- 可选：上传后自动编码索引到 ChromaDB
"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.orm import UploadedImage

logger = logging.getLogger(__name__)

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_THUMBNAIL_SIZE = (256, 256)


class UploadService:
    """处理商品图片的上传、存储、缩略图生成。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()

    async def upload_image(
        self,
        filename: str,
        file_data: bytes,
        mime_type: str,
        view_type: str = "main",
        product_group_id: Optional[str] = None,
    ) -> UploadedImage:
        """
        处理单张图片上传。

        Args:
            filename: 原始文件名
            file_data: 文件字节数据
            mime_type: MIME 类型
            view_type: main / detail / packaging
            product_group_id: 产品组 UUID（同一商品的多视角图片共享）

        Returns:
            UploadedImage ORM 记录
        """
        # 验证
        if mime_type not in ALLOWED_MIME_TYPES:
            raise ValueError(f"不支持的图片类型: {mime_type}，允许: {ALLOWED_MIME_TYPES}")

        max_bytes = self.settings.max_upload_size_mb * 1024 * 1024
        if len(file_data) > max_bytes:
            raise ValueError(f"文件过大: {len(file_data)} bytes (最大 {max_bytes})")

        # 生成存储路径
        product_group_id = product_group_id or str(uuid.uuid4())
        file_ext = Path(filename).suffix or ".jpg"
        storage_name = f"{uuid.uuid4().hex}{file_ext}"
        storage_path = self.settings.UPLOAD_DIR / storage_name
        storage_path.parent.mkdir(parents=True, exist_ok=True)

        # 保存原图
        storage_path.write_bytes(file_data)

        # 读取图片尺寸 + 生成缩略图
        pil_image = Image.open(storage_path)
        width, height = pil_image.size

        thumbnail_name = f"thumb_{storage_name}"
        thumbnail_path = self.settings.UPLOAD_DIR / thumbnail_name
        pil_image.thumbnail(MAX_THUMBNAIL_SIZE)
        # JPEG 不支持 RGBA/P 模式，需转换为 RGB
        if pil_image.mode in ("RGBA", "P", "LA"):
            pil_image = pil_image.convert("RGB")
        pil_image.save(thumbnail_path, format="JPEG", quality=80)

        # 创建数据库记录
        record = UploadedImage(
            filename=filename,
            storage_path=str(storage_path),
            view_type=view_type,
            product_group_id=product_group_id,
            width=width,
            height=height,
            file_size_bytes=len(file_data),
            thumbnail_path=str(thumbnail_path),
        )
        self.db.add(record)
        await self.db.commit()
        await self.db.refresh(record)

        logger.info(
            "Image uploaded: id=%d, file='%s', size=%dx%d, view=%s, group=%s",
            record.id, filename, width, height, view_type, product_group_id,
        )

        return record

    async def upload_multiple(
        self,
        files: list[tuple[str, bytes, str, str]],  # (filename, data, mime_type, view_type)
        product_group_id: Optional[str] = None,
    ) -> list[UploadedImage]:
        """批量上传多张图片（同一商品组）。"""
        product_group_id = product_group_id or str(uuid.uuid4())
        records = []
        for filename, data, mime_type, view_type in files:
            record = await self.upload_image(
                filename=filename,
                file_data=data,
                mime_type=mime_type,
                view_type=view_type,
                product_group_id=product_group_id,
            )
            records.append(record)
        return records

    async def get_image(self, image_id: int) -> Optional[UploadedImage]:
        """根据 ID 获取图片记录。"""
        result = await self.db.execute(
            select(UploadedImage).where(UploadedImage.id == image_id)
        )
        return result.scalar_one_or_none()

    async def get_images_by_group(self, group_id: str) -> list[UploadedImage]:
        """获取同一商品组的所有图片。"""
        result = await self.db.execute(
            select(UploadedImage).where(UploadedImage.product_group_id == group_id)
        )
        return list(result.scalars().all())

    async def delete_image(self, image_id: int) -> bool:
        """删除图片记录 + 磁盘文件。"""
        record = await self.get_image(image_id)
        if not record:
            return False

        # 删除磁盘文件
        for fpath in [record.storage_path, record.thumbnail_path]:
            if fpath:
                p = Path(fpath)
                if p.exists():
                    p.unlink()

        await self.db.delete(record)
        await self.db.commit()
        return True

    @staticmethod
    def pil_to_base64(image: Image.Image, format: str = "JPEG") -> str:
        """PIL Image → base64 字符串。"""
        import base64
        from io import BytesIO
        buffer = BytesIO()
        image.convert("RGB").save(buffer, format=format, quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")
