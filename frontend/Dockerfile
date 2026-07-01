# ── 智能商品标题生成（多模态版）— 前端服务 ──────────────
# 多阶段构建: Node 构建 → Nginx 提供静态文件 + API 反向代理
#
# 构建: docker build -t multimodal-frontend .
# 运行: docker run -p 5173:80 multimodal-frontend

# ═══ Stage 1: Node 构建 ═══════════════════════════════════
FROM node:22-alpine AS build

WORKDIR /app

# 利用 Docker 层缓存：先装依赖
COPY package*.json .
RUN npm ci

# 复制源码
COPY . .

# 类型检查 + Vite 构建
RUN npm run build

# ═══ Stage 2: Nginx 生产运行 ═══════════════════════════════
FROM nginx:alpine

# 静态文件
COPY --from=build /app/dist /usr/share/nginx/html

# Nginx 配置（SPA 路由 + API 反向代理 + SSE 流式支持）
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -qO- http://localhost:80/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
