@echo off
chcp 65001 >nul
title 智能商品标题生成 - 多模态版

echo.
echo ╔══════════════════════════════════════════════════════╗
echo ║     🧠 智能商品标题生成 - 多模态版                  ║
echo ║     Chinese-CLIP + RAG + LLM (百炼 Qwen)            ║
echo ╚══════════════════════════════════════════════════════╝
echo.

cd /d "%~dp0"

:: ── 检查 Python 虚拟环境 ──
if not exist "backend\.venv\Scripts\python.exe" (
    echo [ERROR] 未找到 Python 虚拟环境，请先运行:
    echo   cd backend
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

:: ── 检查 .env 文件 ──
if not exist "backend\.env" (
    echo [WARN] 未找到 backend\.env 文件，复制 .env.example ...
    copy "backend\.env.example" "backend\.env" >nul
    echo   请编辑 backend\.env 填入 API Key
)

:: ── 确保数据目录存在 ──
if not exist "backend\data" mkdir "backend\data"
if not exist "backend\data\uploads" mkdir "backend\data\uploads"
if not exist "backend\data\chroma" mkdir "backend\data\chroma"
if not exist "backend\data\seed" mkdir "backend\data\seed"

:: ── 检查 Node 依赖 ──
if not exist "frontend\node_modules" (
    echo [INFO] 安装前端依赖...
    cd frontend
    call npm install
    cd ..
)

:: ── 启动后端 (后台) ──
echo [1/2] 启动后端服务 (FastAPI + Uvicorn :8000) ...
start "Multimodal-Backend" cmd /c "cd /d %~dp0backend && set HF_ENDPOINT=https://hf-mirror.com && set PYTHONIOENCODING=utf-8 && .venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"

:: 等待后端就绪
echo    等待后端启动...
timeout /t 5 /nobreak >nul

:: ── 启动前端 ──
echo [2/2] 启动前端开发服务器 (Vite :5173) ...
start "Multimodal-Frontend" cmd /c "cd /d %~dp0frontend && npm run dev"

:: 等待前端就绪
timeout /t 3 /nobreak >nul

echo.
echo ═══════════════════════════════════════════════════════
echo   ✅ 服务已启动！
echo.
echo   📍 前端页面:   http://localhost:5173
echo   📍 后端API:    http://localhost:8000
echo   📍 API文档:    http://localhost:8000/docs
echo   📍 健康检查:   http://localhost:8000/health
echo.
echo   按任意键停止所有服务...
echo ═══════════════════════════════════════════════════════
pause >nul

:: ── 停止服务 ──
echo 正在停止服务...
taskkill /FI "WINDOWTITLE eq Multimodal-Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Multimodal-Frontend*" /T /F >nul 2>&1
echo 服务已停止。
