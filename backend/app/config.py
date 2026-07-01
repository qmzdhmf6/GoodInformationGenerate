"""
Pydantic Settings – 配置管理单例

从 .env 文件和环境变量加载所有配置项。
"""

from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Paths ──────────────────────────────────────────────
    PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
    DATA_DIR: Path = PROJECT_ROOT / "data"
    UPLOAD_DIR: Path = DATA_DIR / "uploads"
    CHROMA_DIR: Path = DATA_DIR / "chroma"
    SEED_DIR: Path = DATA_DIR / "seed"
    SQLITE_PATH: Path = DATA_DIR / "app.db"

    # ── Chinese-CLIP ───────────────────────────────────────
    clip_model_name: str = "OFA-Sys/chinese-clip-vit-base-patch16"
    clip_device: str = "cpu"          # "cuda" if available
    clip_embedding_dim: int = 512

    # ── LLM Provider ───────────────────────────────────────
    llm_provider: str = "anthropic"   # "anthropic" | "openai" | "qwen" | "custom"
    llm_default_model: str = "claude-sonnet-4-20250514"
    llm_vision_model: str = "claude-sonnet-4-20250514"
    llm_fast_model: str = "claude-haiku-4-5-20251001"  # 视觉分析/接地验证用快速模型
    llm_max_image_dim: int = 1024  # 发送给 Vision LLM 前缩放到的最大边长（节省带宽+加速）

    # API Keys (fill via .env)
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    qwen_api_key: str = ""
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    # ── RAG ────────────────────────────────────────────────
    rag_default_top_k: int = 5
    rag_similarity_threshold: float = 0.5

    # ── Title Cache ────────────────────────────────────────
    title_cache_enabled: bool = True
    title_cache_similarity_threshold: float = 0.95  # 视觉相似度>0.95直接复用KB标题

    # ── ChromaDB ───────────────────────────────────────────
    chroma_collection_name: str = "product_embeddings"

    # ── Upload limits ──────────────────────────────────────
    max_upload_size_mb: int = 10
    max_images_per_product: int = 5

    # ── LLM Retry ─────────────────────────────────────────
    llm_max_retries: int = 3
    llm_retry_backoff_base: float = 1.5  # 指数退避基数（秒）

    # ── Rate Limit ────────────────────────────────────────
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 30  # 生成类接口每分钟限制

    # ── Server ─────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # ── Logging ────────────────────────────────────────────
    log_level: str = "INFO"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """返回 Settings 单例。"""
    return Settings()
