"""
滑动窗口限流中间件

按客户端 IP 限制生成类接口（POST /smart/generate）的请求频率。
使用内存中的滑动窗口，无需 Redis 等外部依赖。

内存管理：每 500 次请求触发一次过期 IP 清理，防止 _windows dict
在公网部署场景下无限增长。
"""

import time
import logging
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import get_settings

logger = logging.getLogger(__name__)

# 限流路径（生成类接口）
RATE_LIMITED_PATHS = {
    "/api/v1/smart/generate",
    "/api/v1/smart/generate-stream",
}

# 每 N 次 dispatch 触发一次过期 IP 清理
CLEANUP_INTERVAL = 500


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    基于 IP 的滑动窗口限流。

    每个 IP 在窗口期内最多允许 N 次请求。
    窗口大小固定为 60 秒，请求限制由配置项 rate_limit_requests_per_minute 决定。
    """

    def __init__(self, app):
        super().__init__(app)
        settings = get_settings()
        self.enabled = settings.rate_limit_enabled
        self.max_requests = settings.rate_limit_requests_per_minute
        self.window_seconds = 60
        self._windows: dict[str, deque] = defaultdict(lambda: deque(maxlen=self.max_requests * 2))
        self._dispatch_count = 0  # 用于触发定期清理

    async def dispatch(self, request: Request, call_next):
        if not self.enabled:
            return await call_next(request)

        # 只对限流路径生效
        if request.url.path not in RATE_LIMITED_PATHS:
            return await call_next(request)

        client_ip = self._get_client_ip(request)
        now = time.monotonic()
        window = self._windows[client_ip]

        # 清理当前 IP 的过期记录
        cutoff = now - self.window_seconds
        while window and window[0] < cutoff:
            window.popleft()

        # 定期清理整个 _windows dict 中已无活跃记录的过期 IP
        self._dispatch_count += 1
        if self._dispatch_count % CLEANUP_INTERVAL == 0:
            self._cleanup_stale_ips(cutoff)

        # 检查是否超限
        if len(window) >= self.max_requests:
            wait = int(self.window_seconds - (now - window[0]))
            logger.warning("Rate limit exceeded: ip=%s, count=%d/%d", client_ip, len(window), self.max_requests)
            return JSONResponse(
                status_code=429,
                content={
                    "detail": f"请求过于频繁，请 {wait} 秒后再试",
                    "retry_after_seconds": wait,
                },
                headers={"Retry-After": str(wait)},
            )

        window.append(now)
        return await call_next(request)

    def _cleanup_stale_ips(self, cutoff: float) -> None:
        """移除所有滑动窗口已空的 IP 条目，释放内存。"""
        stale = [
            ip for ip, w in self._windows.items()
            if not w or (w and w[-1] < cutoff)
        ]
        for ip in stale:
            del self._windows[ip]
        if stale:
            logger.debug("RateLimit: cleaned up %d stale IP entries", len(stale))

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        """获取客户端真实 IP（支持代理）。"""
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip
        host = request.client.host if request.client else "unknown"
        return host
