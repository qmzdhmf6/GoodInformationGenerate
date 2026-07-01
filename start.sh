#!/bin/bash
# 智能商品标题生成 - 启动脚本 (Git Bash / Linux / macOS)

set -e

echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║     🧠 智能商品标题生成 - 多模态版                  ║"
echo "║     Chinese-CLIP + RAG + LLM (百炼 Qwen)            ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# ── 检查 Python 虚拟环境 ──
if [ ! -f "backend/.venv/Scripts/python" ] && [ ! -f "backend/.venv/bin/python" ]; then
    echo "[ERROR] 未找到 Python 虚拟环境"
    echo "  请先运行: cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt"
    exit 1
fi

# 找到 Python 路径
if [ -f "backend/.venv/Scripts/python" ]; then
    PYTHON="backend/.venv/Scripts/python"
elif [ -f "backend/.venv/bin/python" ]; then
    PYTHON="backend/.venv/bin/python"
fi

# ── 检查 .env 文件 ──
if [ ! -f "backend/.env" ]; then
    echo "[WARN] 未找到 backend/.env，从 .env.example 复制..."
    cp backend/.env.example backend/.env
    echo "  请编辑 backend/.env 填入 API Key"
fi

# ── 检查 Node 依赖 ──
if [ ! -d "frontend/node_modules" ]; then
    echo "[INFO] 安装前端依赖..."
    cd frontend && npm install && cd ..
fi

# ── 启动后端 (后台) ──
echo "[1/2] 启动后端服务 (FastAPI :8000) ..."
export HF_ENDPOINT=https://hf-mirror.com
export PYTHONIOENCODING=utf-8
$PYTHON -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!
echo "  后端 PID: $BACKEND_PID"

sleep 4

# ── 启动前端 (后台) ──
echo "[2/2] 启动前端开发服务器 (Vite :5173) ..."
cd frontend && npm run dev &
FRONTEND_PID=$!
cd "$SCRIPT_DIR"
echo "  前端 PID: $FRONTEND_PID"

sleep 3

echo ""
echo "═══════════════════════════════════════════════════════"
echo "  ✅ 服务已启动！"
echo ""
echo "  📍 前端页面:   http://localhost:5173"
echo "  📍 后端API:    http://localhost:8000"
echo "  📍 API文档:    http://localhost:8000/docs"
echo ""
echo "  按 Ctrl+C 停止所有服务"
echo "═══════════════════════════════════════════════════════"

# 捕获退出信号
trap "echo '正在停止服务...'; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit 0" INT TERM

wait
