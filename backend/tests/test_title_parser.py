"""
单元测试：标题 JSON 解析器 (TitleGenerationService._parse_title_json)

纯函数测试，不依赖任何外部服务。
"""

import pytest
from app.services.title_service import TitleGenerationService


class TestParseTitleJson:
    """LLM 返回 JSON 的解析逻辑"""

    def test_valid_json(self):
        """完整的有效 JSON。"""
        raw = '{"title": "Baseus iPhone 15 Pro 超薄透明防摔手机壳", "alternatives": ["备选1", "备选2"], "reasoning": "因为..."}'
        result = TitleGenerationService._parse_title_json(raw)
        assert result["title"] == "Baseus iPhone 15 Pro 超薄透明防摔手机壳"
        assert len(result["alternatives"]) == 2
        assert result["reasoning"] == "因为..."

    def test_json_embedded_in_text(self):
        """JSON 被 Markdown 或解释文本包裹 — 应提取中间的 JSON 块。"""
        raw = '''Here is the result:
```json
{"title": "测试标题", "alternatives": [], "reasoning": ""}
```
Hope this helps!'''
        result = TitleGenerationService._parse_title_json(raw)
        assert result["title"] == "测试标题"

    def test_plain_text_fallback(self):
        """非 JSON 纯文本 — 整个文本当标题。"""
        raw = "这是一段普通的标题文本，没有JSON结构。"
        result = TitleGenerationService._parse_title_json(raw)
        assert result["title"] == raw.strip()
        assert result["alternatives"] == []
        assert result["reasoning"] == ""

    def test_malformed_json_with_braces(self):
        """包含不完整 JSON 但有大括号 — 应尽力提取。"""
        raw = '前言... {"title": "有效标题", "alternatives": ["A"]} 后记...'
        result = TitleGenerationService._parse_title_json(raw)
        assert result["title"] == "有效标题"
        assert result["alternatives"] == ["A"]

    def test_empty_string(self):
        """空字符串 — 应返回空标题。"""
        result = TitleGenerationService._parse_title_json("")
        assert result["title"] == ""

    def test_json_without_title_field(self):
        """JSON 中没有 title 字段 — 整个 JSON 字符串作为兜底。"""
        raw = '{"foo": "bar"}'
        result = TitleGenerationService._parse_title_json(raw)
        # 因为 JSON 能成功解析，返回解析后的 dict，但没有 title 则为空字符串
        assert result["title"] == ""
        assert result["alternatives"] == []

    def test_unicode_chinese(self):
        """中文字符正确处理（不产生乱码）。"""
        raw = '{"title": "苹果 iPhone 15 Pro Max 深空黑色 256GB 国行"}'
        result = TitleGenerationService._parse_title_json(raw)
        assert "iPhone" in result["title"]
        assert "深空黑色" in result["title"]
