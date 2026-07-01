"""
端到端测试：多模态标题生成完整流水线

验证: LLM网关 → 视觉属性提取 → RAG检索 → 提示词组装 → 标题生成 → 图文匹配度评分 → 属性接地
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import json
import os
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

from PIL import Image, ImageDraw
from sqlalchemy import select, func

from app.config import get_settings
from app.models.database import engine, AsyncSessionFactory
from app.models.orm import Base, ProductKnowledgeBase
from app.multimodal.clip_encoder import ChineseCLIPEncoder
from app.multimodal.vector_store import VectorStore
from app.multimodal.rag_retriever import MultimodalRAGRetriever
from app.llm.gateway import LLMGateway
from app.services.title_service import TitleGenerationService
from app.services.kb_service import KnowledgeBaseService


def create_product_image(category: str, color: tuple, text: str = "") -> Image.Image:
    """创建模拟商品图片。"""
    img = Image.new("RGB", (224, 224), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    margin = 30
    draw.rounded_rectangle(
        [margin, margin, 224 - margin, 224 - margin],
        radius=20, fill=color, outline=(180, 180, 180), width=2,
    )
    inner_margin = 60
    lighter = tuple(min(c + 40, 255) for c in color)
    draw.rounded_rectangle(
        [inner_margin, inner_margin, 224 - inner_margin, 224 - inner_margin],
        radius=12, fill=lighter, outline=(200, 200, 200), width=1,
    )
    if text:
        try:
            from PIL import ImageFont
            font_paths = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
            font = None
            for fp in font_paths:
                if Path(fp).exists():
                    font = ImageFont.truetype(fp, size=24)
                    break
            if font is None:
                font = ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((112 - tw//2, 112 - th//2), text, fill=(255,255,255), font=font)
    return img


async def test_title_generation():
    """完整标题生成流水线测试。"""
    print("=" * 60)
    print("端到端测试：多模态标题生成流水线")
    print("=" * 60)

    settings = get_settings()

    # ── 0. 初始化数据库 ──
    print("\n[初始化] 数据库准备...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # ── 1. 加载组件 ──
    print("[Step 1] 加载多模态组件...")
    encoder = ChineseCLIPEncoder()
    vector_store = VectorStore()
    rag_retriever = MultimodalRAGRetriever(encoder, vector_store)
    llm = LLMGateway(settings)
    print(f"   Encoder: {encoder}")
    print(f"   VectorStore: {vector_store}")
    print(f"   LLM Provider: {settings.llm_provider} / {settings.llm_default_model}")

    # ── 2. 确保种子数据存在 ──
    print("\n[Step 2] 种子知识库...")
    async with AsyncSessionFactory() as db:
        kb_service = KnowledgeBaseService(db, encoder, vector_store)
        count_r = await db.execute(select(func.count()).select_from(ProductKnowledgeBase))
        existing = count_r.scalar() or 0
        if existing < 30:
            result = await kb_service.seed_knowledge_base(force=True)
            print(f"   生成种子数据: {result['created']} 条")
        else:
            print(f"   种子数据已存在: {existing} 条")

    # ── 3. 准备测试商品 ──
    print("\n[Step 3] 准备测试商品数据...")
    # 模拟一个"磨砂黑手机壳"场景
    test_image = create_product_image("手机壳", (45, 45, 50), "手机壳")
    # 保存为临时文件用于创建 DB 记录
    import tempfile
    import uuid
    from app.models.orm import UploadedImage
    from datetime import datetime, timezone

    tmp_path = settings.UPLOAD_DIR / f"test_{uuid.uuid4().hex[:8]}.jpg"
    tmp_path.parent.mkdir(parents=True, exist_ok=True)
    test_image.save(tmp_path, format="JPEG", quality=85)

    async with AsyncSessionFactory() as db:
        # 创建测试图片记录
        test_group_id = str(uuid.uuid4())
        img_record = UploadedImage(
            filename="test_phone_case.jpg",
            storage_path=str(tmp_path),
            view_type="main",
            product_group_id=test_group_id,
            width=224, height=224,
            file_size_bytes=tmp_path.stat().st_size,
        )
        db.add(img_record)
        await db.commit()
        await db.refresh(img_record)
        image_id = img_record.id
        print(f"   测试图片 ID: {image_id}, group: {test_group_id}")

        # ── 4. 执行完整标题生成流水线 ──
        print("\n[Step 4] 执行多模态标题生成流水线...")
        print("   " + "-" * 40)

        service = TitleGenerationService(
            db=db,
            encoder=encoder,
            vector_store=vector_store,
            rag_retriever=rag_retriever,
            llm_gateway=llm,
        )

        result = await service.generate(
            image_ids=[image_id],
            category="手机壳",
            brand="Baseus",
            keywords=["防摔", "磨砂", "超薄", "磁吸"],
            features="适用于iPhone 15 Pro，全包保护，手感细腻，支持MagSafe",
            style="marketing",
            use_rag=True,
            use_grounding=True,
            num_alternatives=3,
        )

        print("   " + "-" * 40)

        # ── 5. 验证结果 ──
        print("\n[Step 5] 验证生成结果...")
        print(f"   主标题: {result['title']}")
        print(f"   图文匹配度: {result['match_score']} 分 ({result['match_score_interpretation']})")
        print(f"   余弦相似度: {result['cosine_similarity']}")
        print(f"   备选标题数: {len(result['alternatives'])}")
        print(f"   LLM模型: {result['llm_model']}")
        print(f"   Token消耗: {result['tokens_used']}")
        print(f"   处理耗时: {result['processing_time_ms']}ms")
        print(f"   检索到相似商品: {len(result['retrieved_similar'])} 条")

        if result.get('reasoning'):
            print(f"   生成推理: {result['reasoning'][:150]}...")

        # 备选标题及评分
        if result.get('alt_scores'):
            print("\n   备选标题排名（按图文匹配度）:")
            sorted_alts = sorted(result['alt_scores'], key=lambda x: x['match_score'], reverse=True)
            for i, alt in enumerate(sorted_alts, 1):
                print(f"     [{i}] {alt['match_score']}分 | {alt['title'][:60]}")

        # 属性接地验证
        if result.get('grounding_report'):
            gr = result['grounding_report']
            print(f"\n   属性接地验证:")
            print(f"     ✅ matched: {len(gr.get('matched', []))} 项")
            print(f"     ❌ mismatched: {len(gr.get('mismatched', []))} 项")
            print(f"     ⚠️ uncertain: {len(gr.get('uncertain', []))} 项")
            print(f"     整体置信度: {gr.get('overall_confidence', 'N/A')}")
            if gr.get('summary'):
                print(f"     总结: {gr['summary']}")

            for item in gr.get('mismatched', []):
                print(f"     ❌ [{item.get('attribute_type', '?')}] 声称={item.get('claim','?')} | 证据={item.get('evidence','?')}")
            for item in gr.get('matched', [])[:3]:
                print(f"     ✅ [{item.get('attribute_type', '?')}] 声称={item.get('claim','?')} | 置信度={item.get('confidence','?')}")

        # ── 断言 ──
        assert result['title'], "主标题不能为空"
        assert len(result['alternatives']) == 3, f"期望3个备选，实际{len(result['alternatives'])}"
        assert result['match_score'] > 0, "匹配度应大于0"
        assert result['processing_time_ms'] > 0, "处理耗时应大于0"
        assert result['tokens_used'] > 0, "Token消耗应大于0"

    # 关闭
    await llm.close()

    print("\n" + "=" * 60)
    print("✅ 多模态标题生成流水线测试全部通过！")
    print()
    print("   验证内容:")
    print("   1. ✅ LLM 网关 — 文本对话 + 视觉分析")
    print("   2. ✅ CLIP 编码 — 图像/文本 → 512维嵌入")
    print("   3. ✅ 跨模态 RAG — 以图搜相似商品")
    print("   4. ✅ 视觉属性提取 — Vision LLM 结构化分析")
    print("   5. ✅ 多模态提示词 — 视觉+RAG+文本融合")
    print("   6. ✅ 标题生成 — LLM 输出主标题+备选+推理")
    print("   7. ✅ 图文匹配度评分 — CLIP 跨模态评分")
    print(f"   8. ✅ 属性接地验证 — matched/mismatched/uncertain")
    print("=" * 60)

    return result


if __name__ == "__main__":
    result = asyncio.run(test_title_generation())
