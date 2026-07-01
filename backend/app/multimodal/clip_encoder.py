"""
Chinese-CLIP 编码器 — 图像与文本共享 512 维嵌入空间

使用阿里达摩院 OFA-Sys/chinese-clip-vit-base-patch16 模型：
- 视觉编码器: ViT-B/16, hidden_size=768 → 投影至 512
- 文本编码器: RoBERTa-wwm-ext-base-chinese, hidden_size=768 → 投影至 512
- 所有嵌入输出经过 L2 归一化，余弦相似度 = 点积
"""

import asyncio
import logging
from typing import Optional

import numpy as np
import torch
from PIL import Image
from transformers import ChineseCLIPProcessor, ChineseCLIPModel

from app.config import get_settings

logger = logging.getLogger(__name__)


class ChineseCLIPEncoder:
    """
    将图片和中文文本编码到共享的 512 维向量空间。

    用法:
        encoder = ChineseCLIPEncoder()
        img_emb = encoder.encode_image(image)        # -> np.ndarray (512,)
        txt_emb = encoder.encode_text("手机壳")        # -> np.ndarray (512,)
        sim = encoder.compute_similarity(img_emb, txt_emb)  # -> float
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        embedding_dim: Optional[int] = None,
    ):
        settings = get_settings()

        self.model_name = model_name or settings.clip_model_name
        self.device = device or settings.clip_device
        self.embedding_dim = embedding_dim or settings.clip_embedding_dim

        logger.info("Loading Chinese-CLIP model: %s on %s", self.model_name, self.device)

        self.model = ChineseCLIPModel.from_pretrained(self.model_name).to(self.device)
        self.processor = ChineseCLIPProcessor.from_pretrained(self.model_name)

        # 推理优化
        self.model.eval()
        for param in self.model.parameters():
            param.requires_grad = False

        # 文本嵌入缓存（提示词模板等固定文本会反复编码）
        self._text_cache: dict[str, np.ndarray] = {}
        self._text_cache_max = 200

        logger.info("Chinese-CLIP model loaded successfully (dim=%d)", self.embedding_dim)

    # ── Image Encoding ────────────────────────────────────────

    def encode_image(self, image: Image.Image) -> np.ndarray:
        """
        编码单张 PIL 图片 → 512 维 L2 归一化向量。

        Args:
            image: RGB PIL Image，会自动 resize 到 224x224

        Returns:
            np.ndarray of shape (512,), dtype float32, L2 norm = 1.0
        """
        inputs = self.processor(images=image, return_tensors="pt")
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.inference_mode():
            output = self.model.get_image_features(**inputs)
            image_features = output.pooler_output

        return self._to_normalized_numpy(image_features)

    def encode_image_batch(self, images: list[Image.Image]) -> np.ndarray:
        """
        批量编码图片。

        Args:
            images: PIL Image 列表

        Returns:
            np.ndarray of shape (N, 512), L2 归一化
        """
        inputs = self.processor(images=images, return_tensors="pt")
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.inference_mode():
            output = self.model.get_image_features(**inputs)
            image_features = output.pooler_output

        return self._to_normalized_numpy(image_features)

    # ── Text Encoding ─────────────────────────────────────────

    def encode_text(self, text: str) -> np.ndarray:
        """
        编码中文文本 → 512 维 L2 归一化向量（带 LRU 缓存）。

        Args:
            text: 中文文本字符串

        Returns:
            np.ndarray of shape (512,), L2 norm = 1.0
        """
        if text in self._text_cache:
            return self._text_cache[text].copy()

        inputs = self.processor(text=text, return_tensors="pt", padding=True)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.inference_mode():
            output = self.model.get_text_features(**inputs)
            text_features = output.pooler_output

        result = self._to_normalized_numpy(text_features)

        # LRU eviction
        if len(self._text_cache) >= self._text_cache_max:
            # 删除最早插入的条目
            oldest = next(iter(self._text_cache))
            del self._text_cache[oldest]
        self._text_cache[text] = result.copy()

        return result

    def encode_text_batch(self, texts: list[str]) -> np.ndarray:
        """
        批量编码文本。

        Args:
            texts: 文本列表

        Returns:
            np.ndarray of shape (N, 512), L2 归一化
        """
        inputs = self.processor(text=texts, return_tensors="pt", padding=True)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.inference_mode():
            output = self.model.get_text_features(**inputs)
            text_features = output.pooler_output

        return self._to_normalized_numpy(text_features)

    # ── Similarity ────────────────────────────────────────────

    def compute_similarity(
        self,
        embedding_a: np.ndarray,
        embedding_b: np.ndarray,
    ) -> float:
        """
        计算两个 L2 归一化嵌入之间的余弦相似度。

        由于嵌入已做 L2 归一化，余弦相似度 = 点积。

        Args:
            embedding_a: (512,) 归一化向量
            embedding_b: (512,) 归一化向量

        Returns:
            float，范围 [-1, 1]，越高越相似
        """
        return float(np.dot(embedding_a, embedding_b))

    def compute_similarity_matrix(
        self,
        image_embeddings: np.ndarray,
        text_embeddings: np.ndarray,
    ) -> np.ndarray:
        """
        批量计算图文相似度矩阵。

        Args:
            image_embeddings: (M, 512)
            text_embeddings: (N, 512)

        Returns:
            (M, N) 相似度矩阵
        """
        return np.matmul(image_embeddings, text_embeddings.T)

    # ── Async Wrappers (在线程池中执行，避免阻塞事件循环) ────────

    async def aencode_image(self, image: Image.Image) -> np.ndarray:
        """异步版 encode_image — 在线程池中运行 CPU 密集型推理。"""
        return await asyncio.to_thread(self.encode_image, image)

    async def aencode_image_batch(self, images: list[Image.Image]) -> np.ndarray:
        """异步版 encode_image_batch。"""
        return await asyncio.to_thread(self.encode_image_batch, images)

    async def aencode_text(self, text: str) -> np.ndarray:
        """异步版 encode_text — 在线程池中运行 CPU 密集型推理。"""
        return await asyncio.to_thread(self.encode_text, text)

    async def aencode_text_batch(self, texts: list[str]) -> np.ndarray:
        """异步版 encode_text_batch。"""
        return await asyncio.to_thread(self.encode_text_batch, texts)

    # ── Helpers ───────────────────────────────────────────────

    def _to_normalized_numpy(self, features: torch.Tensor) -> np.ndarray:
        """torch.Tensor → L2 归一化 → numpy array"""
        features = features / features.norm(dim=-1, keepdim=True)
        return features.cpu().numpy().squeeze()

    def __repr__(self) -> str:
        return f"ChineseCLIPEncoder(model={self.model_name}, device={self.device}, dim={self.embedding_dim})"
