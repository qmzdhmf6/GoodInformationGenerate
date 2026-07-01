"""
图片上传 API 端点
"""

import logging
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Form
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.schemas import ImageUploadResponse, ImageDetailResponse
from app.services.upload_service import UploadService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/uploads", tags=["图片上传"])


@router.post("/images", response_model=list[ImageUploadResponse])
async def upload_images(
    files: list[UploadFile] = File(..., description="图片文件（最多5张）"),
    view_types: str = Form(default="main", description="JSON数组，如 ['main','detail']"),
    product_group_id: Optional[str] = Form(default=None),
    db: AsyncSession = Depends(get_db),
):
    """
    上传一张或多张商品图片。

    支持指定每张图的视角类型 (main/detail/packaging)。
    所有图片归属同一个 product_group_id。
    """
    import json
    import traceback

    try:
        view_type_list = json.loads(view_types) if isinstance(view_types, str) else view_types
    except (json.JSONDecodeError, TypeError):
        view_type_list = ["main"]

    if len(files) > 5:
        raise HTTPException(status_code=400, detail="最多上传5张图片")

    if len(view_type_list) < len(files):
        view_type_list = view_type_list + ["main"] * (len(files) - len(view_type_list))

    service = UploadService(db)
    records = []

    for i, file in enumerate(files):
        try:
            # 验证文件
            if not file.filename:
                raise HTTPException(status_code=400, detail=f"文件 {i+1} 没有文件名")
            if file.size and file.size == 0:
                raise HTTPException(status_code=400, detail=f"文件 {file.filename} 是空的")

            mime_type = file.content_type or "image/jpeg"
            if not mime_type.startswith("image/"):
                raise HTTPException(status_code=400, detail=f"文件 {file.filename} 不是图片类型 (收到: {mime_type})")

            contents = await file.read()
            if len(contents) == 0:
                raise HTTPException(status_code=400, detail=f"文件 {file.filename} 内容为空")

            view_type = view_type_list[i] if i < len(view_type_list) else "main"

            record = await service.upload_image(
                filename=file.filename or f"image_{i}.jpg",
                file_data=contents,
                mime_type=mime_type,
                view_type=view_type,
                product_group_id=product_group_id,
            )
            records.append(record)
        except HTTPException:
            raise
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            logger.exception("上传文件失败: %s", file.filename)
            raise HTTPException(status_code=500, detail=f"上传失败({file.filename}): {e}")

    return [
        ImageUploadResponse(
            id=r.id,
            filename=r.filename,
            view_type=r.view_type,
            product_group_id=r.product_group_id,
            width=r.width,
            height=r.height,
            file_size_bytes=r.file_size_bytes,
            thumbnail_url=f"/static/uploads/thumb_{Path(r.storage_path).name}" if r.thumbnail_path else None,
            created_at=r.created_at,
        )
        for r in records
    ]


@router.get("/images/{image_id}", response_model=ImageDetailResponse)
async def get_image(image_id: int, db: AsyncSession = Depends(get_db)):
    """获取单张图片的元数据。"""
    service = UploadService(db)
    record = await service.get_image(image_id)
    if not record:
        raise HTTPException(status_code=404, detail="图片不存在")
    return ImageDetailResponse(
        id=record.id,
        filename=record.filename,
        view_type=record.view_type,
        product_group_id=record.product_group_id,
        width=record.width,
        height=record.height,
        file_size_bytes=record.file_size_bytes,
        embedding_id=record.embedding_id,
        thumbnail_url=f"/static/uploads/thumb_{Path(record.storage_path).name}" if record.thumbnail_path else None,
        created_at=record.created_at,
    )


@router.delete("/images/{image_id}")
async def delete_image(image_id: int, db: AsyncSession = Depends(get_db)):
    """删除图片（同时删除磁盘文件和数据库记录）。"""
    service = UploadService(db)
    ok = await service.delete_image(image_id)
    if not ok:
        raise HTTPException(status_code=404, detail="图片不存在")
    return {"ok": True}


# Path helper (避免循环导入)
from pathlib import Path
