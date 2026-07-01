# 🧠 智能商品标题生成（多模态版）

基于 **Chinese-CLIP + RAG + LLM** 的多模态商品标题智能生成与检索系统。上传商品图片，自动分析图像内容，结合知识库检索，生成高质量的商品标题。

## ✨ 核心功能

- **📸 多模态图像理解** — Chinese-CLIP 视觉编码 + 大模型视觉分析，深度理解商品图片内容
- **🔍 RAG 知识增强** — ChromaDB 向量检索，从知识库中召回相似商品的标题作为生成参考
- **🤖 智能标题生成** — 支持 Anthropic Claude、OpenAI、阿里百炼(Qwen) 等多种 LLM 后端
- **📚 知识库管理** — 商品图片上传、自动向量化、标题缓存，持续积累企业知识资产
- **🎯 语义搜索** — 基于 CLIP 向量的以图搜图 / 以文搜图，快速定位相似商品
- **🐳 一键部署** — Docker Compose 全栈启动，3 分钟上线

## 🏗️ 技术架构

```
┌─────────────────────────────────────────────────────────┐
│                    Frontend (Vue 3)                      │
│               Vite + TypeScript + TailwindCSS             │
│                    Nginx (生产环境)                        │
└──────────────────────┬──────────────────────────────────┘
                       │ HTTP / SSE
┌──────────────────────▼──────────────────────────────────┐
│                 Backend (FastAPI)                         │
│  ┌──────────┬──────────┬───────────┬──────────────────┐ │
│  │ CLIP     │ RAG      │ LLM       │ Knowledge Base   │ │
│  │ Encoder  │ Retriever│ Gateway   │ Service          │ │
│  └──────────┴──────────┴───────────┴──────────────────┘ │
│  ┌──────────┬──────────┬───────────┬──────────────────┐ │
│  │ SQLite   │ ChromaDB │ Rate      │ Request          │ │
│  │ (ORM)    │ (Vector) │ Limiter   │ ID Middleware     │ │
│  └──────────┴──────────┴───────────┴──────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

| 层级 | 技术栈 |
|------|--------|
| 前端 | Vue 3 + TypeScript + Vite + TailwindCSS + Pinia |
| 后端 | FastAPI (Python 3.12) + SQLAlchemy + Alembic |
| 向量库 | ChromaDB + Chinese-CLIP (ViT-B/16) |
| LLM | Anthropic Claude / OpenAI / 阿里百炼 Qwen |
| 部署 | Docker Compose + Nginx |

## 🚀 快速开始

### 方式一：Docker 一键启动（推荐）

```bash
# 1. 克隆项目
git clone https://github.com/qmzdhmf6/GoodInformationGenerate.git
cd GoodInformationGenerate

# 2. 配置 API Key
cp backend/.env.example backend/.env
# 编辑 backend/.env，填入你的 LLM API Key

# 3. 一键启动
docker compose up -d

# 4. 初始化知识库（可选，导入种子数据）
curl -X POST http://localhost:8000/api/v1/kb/seed

# 5. 打开浏览器
# 前端页面: http://localhost:5173
# API 文档: http://localhost:8000/docs
```

### 方式二：本地开发启动

```bash
# 1. 后端
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # 编辑填入 API Key
uvicorn app.main:app --reload --port 8000

# 2. 前端（新终端）
cd frontend
npm install
npm run dev

# 3. 打开 http://localhost:5173
```

> Windows 用户也可直接双击 `start.bat` 一键启动开发环境。

## 📖 API 概览

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/v1/smart/generate` | POST | 🎯 上传商品图片，生成智能标题 |
| `/api/v1/smart/generate-stream` | POST | 同上，SSE 流式返回生成过程 |
| `/api/v1/search/by-image` | POST | 🔍 以图搜图 |
| `/api/v1/search/by-text` | GET | 🔍 语义文本搜索 |
| `/api/v1/kb/items` | GET/POST | 📚 知识库 CRUD |
| `/api/v1/kb/seed` | POST | 🌱 初始化种子知识库 |
| `/api/v1/upload/images` | POST | 📤 批量上传图片 |
| `/health` | GET | ❤️ 健康检查 |
| `/docs` | GET | 📋 Swagger API 文档 |

## ⚙️ 配置说明

在 `backend/.env` 中配置：

```bash
# LLM 提供商选择：anthropic | openai | qwen
LLM_PROVIDER=anthropic
LLM_DEFAULT_MODEL=claude-sonnet-4-20250514

# 填入对应 API Key
ANTHROPIC_API_KEY=sk-ant-xxx
# OPENAI_API_KEY=sk-xxx
# QWEN_API_KEY=sk-xxx

# Chinese-CLIP 模型（首次运行自动下载 ~400MB）
CLIP_MODEL_NAME=OFA-Sys/chinese-clip-vit-base-patch16
CLIP_DEVICE=cpu   # 有 GPU 可改为 cuda

# 限流保护（生成接口）
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS_PER_MINUTE=30
```

## 📁 项目结构

```
GoodInformationGenerate/
├── backend/                    # FastAPI 后端
│   ├── app/
│   │   ├── api/v1/             # API 路由 (smart/search/kb/uploads)
│   │   ├── llm/                # LLM 网关 (支持多提供商)
│   │   ├── middleware/         # 限流、请求ID 中间件
│   │   ├── models/             # ORM 模型 + Pydantic Schema
│   │   ├── multimodal/         # CLIP 编码、向量存储、RAG 检索
│   │   ├── prompts/            # LLM Prompt 模板
│   │   ├── services/           # 业务逻辑层
│   │   └── utils/              # 工具函数
│   ├── migrations/             # Alembic 数据库迁移
│   ├── tests/                  # 测试
│   └── requirements.txt
├── frontend/                   # Vue 3 前端
│   ├── src/
│   │   ├── api/                # API 客户端
│   │   ├── router/             # 路由
│   │   ├── stores/             # Pinia 状态管理
│   │   └── views/              # 页面组件
│   └── package.json
├── docs/                       # 文档
├── test/                       # 测试图片
├── docker-compose.yml          # Docker 编排
├── start.sh / start.bat        # 本地开发启动脚本
└── README.md
```

## 🔒 安全说明

- `.env` 文件包含 API Key，已由 `.gitignore` 排除，**切勿提交到仓库**
- 后端内置请求限流中间件，防止 LLM 接口被滥用
- 上传文件大小限制（默认 10MB），图片数量限制（默认 5 张/商品）

## 📄 License

MIT
