"""
LLM 网关 — 统一的云端大模型调用接口

支持:
- Anthropic Claude (Messages API, 支持视觉)
- OpenAI GPT-4o (Chat Completions API, 支持视觉)
- 阿里百炼 Qwen (DashScope, OpenAI 兼容, 支持视觉)
- 任意 OpenAI 兼容代理 (自定义 base_url)

用法:
    gateway = LLMGateway(settings)
    response = await gateway.chat(messages=[...])
    vision_result = await gateway.vision_analyze(image, prompt)
"""

import asyncio
import base64
import json
import logging
import time
from dataclasses import dataclass, field
from io import BytesIO
from typing import AsyncGenerator, Optional

import httpx
from PIL import Image

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    """LLM 调用统一返回结构。"""
    content: str
    model: str
    provider: str
    tokens_prompt: int = 0
    tokens_completion: int = 0
    latency_ms: int = 0
    raw: dict = field(default_factory=dict, repr=False)


class LLMGateway:
    """
    统一 LLM 调用网关。

    根据配置自动选择 Provider，对上层提供一致的接口。
    """

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(120.0),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=20),
            )
        return self._client

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None

    # ── Retry ──────────────────────────────────────────────

    async def _retry_post(
        self,
        url: str,
        headers: dict,
        json_body: dict,
        label: str = "LLM",
    ) -> httpx.Response:
        """
        带指数退避重试的 HTTP POST 请求。

        对网络超时、临时服务器错误自动重试；401/403 等鉴权错误直接抛出。
        """
        client = await self._get_client()
        max_retries = self.settings.llm_max_retries
        base = self.settings.llm_retry_backoff_base
        last_error = None

        for attempt in range(max_retries + 1):
            try:
                resp = await client.post(url, headers=headers, json=json_body)
                # 4xx 非 429 不重试（客户端错误，如 401 鉴权失败）
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    error_text = resp.text[:500]
                    raise RuntimeError(
                        f"{label} API 调用失败 (status={resp.status_code}): {error_text}"
                    )
                # 2xx 或 429（限流）继续
                if resp.status_code < 500 or resp.status_code == 429:
                    if resp.status_code >= 400:
                        # 429 限流 — 读取 Retry-After 或退避
                        retry_after = resp.headers.get("Retry-After", str(base ** attempt))
                        wait = float(retry_after) if retry_after.isdigit() else base ** attempt
                        logger.warning("%s 被限流(429)，%s 后重试", label, wait)
                        await asyncio.sleep(wait)
                        continue
                    return resp
                # 5xx 重试
                error_text = resp.text[:300]
                raise Exception(f"{label} 服务器错误 (status={resp.status_code}): {error_text}")
            except RuntimeError:
                raise  # 不重试
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    wait = base ** attempt
                    logger.warning(
                        "%s 调用失败 (attempt %d/%d)，%.1fs 后重试: %s",
                        label, attempt + 1, max_retries + 1, wait, e,
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error("%s 已耗尽全部 %d 次重试", label, max_retries + 1)

        raise RuntimeError(f"{label} 调用失败（已重试 {max_retries} 次）: {last_error}")

    # ── Chat (纯文本对话) ─────────────────────────────────

    async def chat(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        response_format: Optional[dict] = None,
    ) -> LLMResponse:
        """
        纯文本对话（不支持图片）。

        Args:
            messages: [{"role": "system/user/assistant", "content": "..."}]
            model: 模型名，默认使用配置的默认模型
            temperature: 温度参数
            max_tokens: 最大输出 token
            response_format: {"type": "json_object"} 可要求JSON输出

        Returns:
            LLMResponse
        """
        provider = self.settings.llm_provider
        model = model or self.settings.llm_default_model

        if provider in ("openai", "qwen", "custom"):
            return await self._chat_openai_compatible(
                messages, model, temperature, max_tokens, response_format
            )
        elif provider == "anthropic":
            return await self._chat_anthropic(
                messages, model, temperature, max_tokens
            )
        else:
            raise ValueError(f"不支持的 LLM Provider: {provider}")

    async def chat_simple(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
    ) -> str:
        """便捷方法：单轮对话，直接返回文本。"""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        response = await self.chat(messages, model=model)
        return response.content

    # ── Vision (图片 + 文本分析) ──────────────────────────

    async def vision_analyze(
        self,
        image: Image.Image,
        prompt: str,
        model: Optional[str] = None,
        system: Optional[str] = None,
        aux_images: Optional[list[Image.Image]] = None,
    ) -> str:
        """
        发送图片 + 文本给视觉模型分析。

        Args:
            image: 主图 PIL Image 对象
            prompt: 分析提示词（如 "提取商品的颜色、材质、风格"）
            model: 模型名，默认用配置的视觉模型
            system: 可选的系统提示词
            aux_images: 可选的辅助图片列表（细节图/包装图等），
                       会和主图一起发送给 Vision LLM

        Returns:
            模型返回的文本内容
        """
        model = model or self.settings.llm_vision_model

        if model.startswith("qwen"):
            model = "qwen3-vl-plus"  # 确保用 VL 模型

        provider = self.settings.llm_provider
        image_b64 = self._pil_to_base64(image)
        mime_type = "image/jpeg"

        # 编码辅助图片
        aux_b64_list = []
        if aux_images:
            for aux_img in aux_images:
                aux_b64_list.append(self._pil_to_base64(aux_img))

        start = time.monotonic()

        if provider in ("openai", "qwen", "custom"):
            content = await self._vision_openai_compatible(
                image_b64, mime_type, prompt, model, system, aux_b64_list
            )
        elif provider == "anthropic":
            content = await self._vision_anthropic(
                image_b64, mime_type, prompt, model, system, aux_b64_list
            )
        else:
            raise ValueError(f"不支持的 LLM Provider: {provider}")

        elapsed = int((time.monotonic() - start) * 1000)
        logger.info("Vision analyze: model=%s, latency=%dms", model, elapsed)
        return content

    # ── Streaming (SSE) ───────────────────────────────────

    async def vision_analyze_stream(
        self,
        image: Image.Image,
        prompt: str,
        model: Optional[str] = None,
        system: Optional[str] = None,
        aux_images: Optional[list[Image.Image]] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Vision LLM 流式输出 — 逐 token yield。

        用法:
            async for chunk in gateway.vision_analyze_stream(img, prompt):
                yield f"data: {json.dumps({'token': chunk})}\n\n"
        """
        model = model or self.settings.llm_vision_model
        provider = self.settings.llm_provider

        image_b64 = self._pil_to_base64(image)
        mime_type = "image/jpeg"

        aux_b64_list = []
        if aux_images:
            for aux_img in aux_images:
                aux_b64_list.append(self._pil_to_base64(aux_img))

        if provider in ("openai", "qwen", "custom"):
            async for chunk in self._stream_openai_compatible(
                image_b64, mime_type, prompt, model, system, aux_b64_list,
            ):
                yield chunk
        elif provider == "anthropic":
            async for chunk in self._stream_anthropic(
                image_b64, mime_type, prompt, model, system, aux_b64_list,
            ):
                yield chunk
        else:
            raise ValueError(f"不支持的 LLM Provider: {provider}")

    # ── OpenAI Streaming ──────────────────────────────────

    async def _stream_openai_compatible(
        self, image_b64: str, mime_type: str, prompt: str,
        model: str, system: Optional[str],
        aux_b64_list: Optional[list[str]] = None,
    ) -> AsyncGenerator[str, None]:
        """OpenAI 兼容流式请求（支持多图）。"""
        client = await self._get_client()
        api_key, base_url = self._get_credentials()

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        content_parts = [
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}"}},
        ]
        if aux_b64_list:
            for aux_b64 in aux_b64_list:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{aux_b64}"},
                })
        content_parts.append({"type": "text", "text": prompt})
        messages.append({"role": "user", "content": content_parts})

        body = {
            "model": model, "messages": messages,
            "temperature": 0.3, "max_tokens": 1024, "stream": True,
        }

        async with client.stream(
            "POST", f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body, timeout=httpx.Timeout(180.0),
        ) as resp:
            if resp.status_code != 200:
                error_text = (await resp.aread()).decode()[:500]
                raise RuntimeError(f"Stream API 失败 (status={resp.status_code}): {error_text}")

            async for line in resp.aiter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    try:
                        data = json.loads(line[6:])
                        delta = data["choices"][0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

    # ── Anthropic Streaming ───────────────────────────────

    async def _stream_anthropic(
        self, image_b64: str, mime_type: str, prompt: str,
        model: str, system: Optional[str],
        aux_b64_list: Optional[list[str]] = None,
    ) -> AsyncGenerator[str, None]:
        """Anthropic 流式请求（支持多图）。"""
        client = await self._get_client()
        api_key = self.settings.anthropic_api_key
        base_url = self.settings.anthropic_base_url.rstrip("/")

        content = [
            {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_b64}},
        ]
        if aux_b64_list:
            for aux_b64 in aux_b64_list:
                content.append({
                    "type": "image",
                    "source": {"type": "base64", "media_type": mime_type, "data": aux_b64},
                })
        content.append({"type": "text", "text": prompt})

        body = {
            "model": model, "messages": [{"role": "user", "content": content}],
            "temperature": 0.3, "max_tokens": 1024, "stream": True,
        }
        if system:
            body["system"] = system

        async with client.stream(
            "POST", f"{base_url}/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
            json=body, timeout=httpx.Timeout(180.0),
        ) as resp:
            if resp.status_code != 200:
                error_text = (await resp.aread()).decode()[:500]
                raise RuntimeError(f"Anthropic Stream API 失败 (status={resp.status_code}): {error_text}")

            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    try:
                        data = json.loads(line[6:])
                        if data.get("type") == "content_block_delta":
                            text = data.get("delta", {}).get("text", "")
                            if text:
                                yield text
                    except (json.JSONDecodeError, KeyError):
                        continue

    # ── OpenAI 兼容实现 (Qwen / OpenAI / Custom) ──────────

    async def _chat_openai_compatible(
        self,
        messages: list[dict],
        model: str,
        temperature: float,
        max_tokens: int,
        response_format: Optional[dict] = None,
    ) -> LLMResponse:
        """OpenAI 兼容的 Chat Completions API 调用（带重试）。"""
        api_key, base_url = self._get_credentials()

        body = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            body["response_format"] = response_format

        start = time.monotonic()
        resp = await self._retry_post(
            url=f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json_body=body,
            label="LLM Chat",
        )
        elapsed = int((time.monotonic() - start) * 1000)

        data = resp.json()
        choice = data["choices"][0]
        content = choice["message"]["content"]
        usage = data.get("usage", {})

        return LLMResponse(
            content=content,
            model=data.get("model", model),
            provider=self.settings.llm_provider,
            tokens_prompt=usage.get("prompt_tokens", 0),
            tokens_completion=usage.get("completion_tokens", 0),
            latency_ms=elapsed,
            raw=data,
        )

    async def _vision_openai_compatible(
        self,
        image_b64: str,
        mime_type: str,
        prompt: str,
        model: str,
        system: Optional[str] = None,
        aux_b64_list: Optional[list[str]] = None,
    ) -> str:
        """OpenAI 兼容的 Vision API 调用（带重试，支持多图）。"""
        api_key, base_url = self._get_credentials()

        messages = []
        if system:
            messages.append({"role": "system", "content": system})

        content_parts = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{image_b64}"},
            },
        ]
        # 辅助图片作为额外的 image_url 块
        if aux_b64_list:
            for aux_b64 in aux_b64_list:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{aux_b64}"},
                })
        content_parts.append({"type": "text", "text": prompt})

        messages.append({"role": "user", "content": content_parts})

        body = {
            "model": model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 1024,
        }

        resp = await self._retry_post(
            url=f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json_body=body,
            label="Vision API",
        )

        data = resp.json()
        return data["choices"][0]["message"]["content"]

    # ── Anthropic 实现 ────────────────────────────────────

    async def _chat_anthropic(
        self,
        messages: list[dict],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        """Anthropic Messages API 调用（带重试）。"""
        api_key = self.settings.anthropic_api_key
        base_url = self.settings.anthropic_base_url.rstrip("/")

        # 提取 system 消息
        system_msg = None
        anthropic_messages = []
        for m in messages:
            if m["role"] == "system":
                system_msg = m["content"]
            else:
                anthropic_messages.append({"role": m["role"], "content": m["content"]})

        body = {
            "model": model,
            "messages": anthropic_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if system_msg:
            body["system"] = system_msg

        start = time.monotonic()
        resp = await self._retry_post(
            url=f"{base_url}/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body=body,
            label="Anthropic Chat",
        )
        elapsed = int((time.monotonic() - start) * 1000)

        data = resp.json()
        content = data["content"][0]["text"]
        usage = data.get("usage", {})

        return LLMResponse(
            content=content,
            model=data.get("model", model),
            provider="anthropic",
            tokens_prompt=usage.get("input_tokens", 0),
            tokens_completion=usage.get("output_tokens", 0),
            latency_ms=elapsed,
            raw=data,
        )

    async def _vision_anthropic(
        self,
        image_b64: str,
        mime_type: str,
        prompt: str,
        model: str,
        system: Optional[str] = None,
        aux_b64_list: Optional[list[str]] = None,
    ) -> str:
        """Anthropic Vision API 调用（带重试，支持多图）。"""
        api_key = self.settings.anthropic_api_key
        base_url = self.settings.anthropic_base_url.rstrip("/")

        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": mime_type,
                    "data": image_b64,
                },
            },
        ]
        # 辅助图片
        if aux_b64_list:
            for aux_b64 in aux_b64_list:
                content.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": mime_type,
                        "data": aux_b64,
                    },
                })
        content.append({"type": "text", "text": prompt})

        body = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0.3,
            "max_tokens": 1024,
        }
        if system:
            body["system"] = system

        resp = await self._retry_post(
            url=f"{base_url}/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body=body,
            label="Anthropic Vision",
        )

        data = resp.json()
        return data["content"][0]["text"]

    # ── Helpers ────────────────────────────────────────────

    def _get_credentials(self) -> tuple[str, str]:
        """根据当前 provider 获取 (api_key, base_url)。"""
        provider = self.settings.llm_provider

        if provider == "openai":
            return self.settings.openai_api_key, self.settings.openai_base_url.rstrip("/")
        elif provider == "qwen":
            return self.settings.qwen_api_key, self.settings.qwen_base_url.rstrip("/")
        elif provider == "custom":
            return self.settings.openai_api_key, self.settings.openai_base_url.rstrip("/")
        else:
            raise ValueError(f"无法获取凭据: provider={provider}")

    def _pil_to_base64(self, image: Image.Image, format: str = "JPEG") -> str:
        """PIL Image → 压缩后 base64 字符串。超过 max_image_dim 的图先缩放到合理尺寸。"""
        max_dim = self.settings.llm_max_image_dim
        w, h = image.size
        if max(w, h) > max_dim:
            ratio = max_dim / max(w, h)
            new_size = (int(w * ratio), int(h * ratio))
            image = image.resize(new_size, Image.LANCZOS)
            logger.debug("Image resized for LLM: %dx%d → %dx%d", w, h, *new_size)

        buffer = BytesIO()
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.save(buffer, format=format, quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")
