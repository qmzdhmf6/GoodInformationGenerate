"""API v1 路由聚合。"""

from fastapi import APIRouter

from app.api.v1.uploads import router as uploads_router
from app.api.v1.search import router as search_router
from app.api.v1.kb import router as kb_router
from app.api.v1.smart import router as smart_router

router = APIRouter()

router.include_router(uploads_router, tags=["图片上传"])
router.include_router(search_router, tags=["跨模态搜索"])
router.include_router(kb_router, tags=["知识库"])
router.include_router(smart_router, tags=["标题生成"])


@router.get("/ping")
async def ping():
    return {"pong": "v1 ready"}
