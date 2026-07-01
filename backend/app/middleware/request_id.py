"""
请求 ID 追踪中间件

为每个请求生成唯一的 request_id，注入到响应头和日志上下文中。
便于在日志中追踪单个请求的全链路。
"""

import uuid
import logging

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    为每个请求注入唯一 ID。

    - 如果请求头已有 X-Request-ID，则沿用（支持分布式追踪）
    - 否则生成一个新的 UUID
    - 将 request_id 写入响应头，方便前端上报错误时定位
    """

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex[:12]
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
