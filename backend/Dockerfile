# ── 智能商品标题生成（多模态版）— 后端服务 ──────────────
# Python 3.12 + FastAPI + Chinese-CLIP + ChromaDB
#
# 构建: docker build -t multimodal-backend .
# 运行: docker run -p 8000:8000 --env-file .env multimodal-backend

FROM python:3.12-slim

WORKDIR /app

# 系统依赖（Pillow 图像处理运行时库 + 中文字体）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo \
    zlib1g \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 应用代码
COPY . .

# 运行时数据目录（通过 volume 持久化）
RUN mkdir -p data/uploads data/chroma data/seed

# HuggingFace 模型缓存路径
ENV HF_HOME=/root/.cache/huggingface
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

# 首次启动会下载 Chinese-CLIP 模型 (~400MB)，通过 hf_cache volume
# 持久化，后续启动从缓存秒级加载。
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
