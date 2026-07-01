"""
知识库管理服务

包含：
- 种子数据生成：用 Pillow 创建合成商品图片 + 嵌入索引
- 知识库 CRUD
- 批量导入
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.orm import ProductKnowledgeBase
from app.multimodal.clip_encoder import ChineseCLIPEncoder
from app.multimodal.vector_store import VectorStore

logger = logging.getLogger(__name__)


# ── 种子数据定义 ────────────────────────────────────────────

SEED_PRODUCTS = [
    # === 手机壳 (6条) ===
    {"title": "iPhone 15 Pro 磨砂黑防摔手机壳 超薄TPU软壳 全包保护", "category": "手机壳", "brand": "Baseus", "keywords": ["防摔","超薄","磨砂","TPU","全包"], "attributes": {"color":"磨砂黑","material":"TPU软胶","style":"简约商务"}, "color": (40, 40, 40)},
    {"title": "三星S24 Ultra 透明防摔手机壳 磁吸MagSafe兼容 军工认证", "category": "手机壳", "brand": "Spigen", "keywords": ["透明","防摔","磁吸","MagSafe","军工"], "attributes": {"color":"透明","material":"PC硬背+TPU边框","style":"现代简约"}, "color": (220, 220, 230)},
    {"title": "小米14 Pro 液态硅胶手机壳 亲肤手感 防指纹 全包保护套", "category": "手机壳", "brand": "小米", "keywords": ["液态硅胶","亲肤","防指纹","全包"], "attributes": {"color":"深蓝色","material":"液态硅胶","style":"简约舒适"}, "color": (20, 40, 100)},
    {"title": "华为Mate 60 Pro 凯夫拉纹理手机壳 超薄碳纤维 商务防摔", "category": "手机壳", "brand": "Pitaka", "keywords": ["凯夫拉","碳纤维","超薄","商务","防摔"], "attributes": {"color":"黑色编织纹","material":"芳纶纤维","style":"高端商务"}, "color": (30, 30, 35)},
    {"title": "iPhone 15 彩色透明手机壳 糖果色 少女心 防摔硅胶保护套", "category": "手机壳", "brand": "Casetify", "keywords": ["彩色","透明","少女","硅胶","防摔"], "attributes": {"color":"粉紫渐变","material":"硅胶+PC","style":"可爱少女"}, "color": (255, 180, 200)},
    {"title": "一加12 真皮手机壳 荔枝纹理 商务轻奢 防摔保护套", "category": "手机壳", "brand": "一加", "keywords": ["真皮","荔枝纹","商务","轻奢","防摔"], "attributes": {"color":"棕色皮革","material":"头层牛皮","style":"商务轻奢"}, "color": (139, 90, 43)},
    # === 蓝牙耳机 (6条) ===
    {"title": "AirPods Pro 2代 蓝牙耳机 主动降噪 H2芯片 空间音频", "category": "蓝牙耳机", "brand": "Apple", "keywords": ["降噪","H2芯片","空间音频","无线"], "attributes": {"color":"白色","material":"塑料","style":"极简"}, "color": (245, 245, 245)},
    {"title": "索尼WF-1000XM5 真无线降噪耳机 Hi-Res音质 蓝牙5.3", "category": "蓝牙耳机", "brand": "Sony", "keywords": ["降噪","Hi-Res","LDAC","蓝牙5.3"], "attributes": {"color":"黑色","material":"塑料+硅胶","style":"科技感"}, "color": (30, 30, 30)},
    {"title": "华为FreeBuds Pro 3 入耳式降噪耳机 星闪连接 长续航", "category": "蓝牙耳机", "brand": "华为", "keywords": ["降噪","星闪","长续航","入耳式"], "attributes": {"color":"银色","material":"金属+塑料","style":"商务科技"}, "color": (180, 180, 190)},
    {"title": "漫步者NeoBuds Pro 2 圈铁降噪耳机 LDAC Hi-Res音质", "category": "蓝牙耳机", "brand": "漫步者", "keywords": ["圈铁","降噪","LDAC","Hi-Res"], "attributes": {"color":"深灰色","material":"塑料","style":"电竞风"}, "color": (60, 60, 65)},
    {"title": "韶音OpenRun Pro 骨传导运动耳机 不入耳 防水 长续航", "category": "蓝牙耳机", "brand": "Shokz", "keywords": ["骨传导","不入耳","防水","运动","长续航"], "attributes": {"color":"黑色","material":"钛合金+硅胶","style":"运动户外"}, "color": (25, 25, 28)},
    {"title": "Beats Studio Buds+ 蓝牙降噪耳机 通透模式 苹果安卓通用", "category": "蓝牙耳机", "brand": "Beats", "keywords": ["降噪","通透模式","苹果安卓通用"], "attributes": {"color":"象牙白","material":"塑料","style":"潮流时尚"}, "color": (250, 245, 235)},
    # === 充电器 (6条) ===
    {"title": "Anker 65W氮化镓充电器 GaN超小体积 Type-C快充 PD协议", "category": "充电器", "brand": "Anker", "keywords": ["氮化镓","65W","超小","Type-C","PD快充"], "attributes": {"color":"白色","material":"PC阻燃","style":"简约"}, "color": (240, 240, 240)},
    {"title": "小米67W氮化镓充电器 兼容65W PD快充 双口Type-C 折叠插脚", "category": "充电器", "brand": "小米", "keywords": ["氮化镓","67W","双口","折叠","PD"], "attributes": {"color":"白色","material":"PC阻燃","style":"简约"}, "color": (235, 235, 240)},
    {"title": "Apple 20W USB-C充电器 iPhone 15/14/13快充 原装正品", "category": "充电器", "brand": "Apple", "keywords": ["20W","USB-C","原装","iPhone快充"], "attributes": {"color":"白色","material":"PC","style":"极简"}, "color": (248, 248, 248)},
    {"title": "倍思100W氮化镓桌面充电站 4口Type-C+USB 多设备同时快充", "category": "充电器", "brand": "倍思", "keywords": ["氮化镓","100W","4口","桌面","多设备"], "attributes": {"color":"深灰色","material":"PC阻燃","style":"桌面工作站"}, "color": (50, 50, 55)},
    {"title": "绿联140W氮化镓充电器 支持PD3.1 MacBook快充 折叠插脚", "category": "充电器", "brand": "绿联", "keywords": ["氮化镓","140W","PD3.1","MacBook","折叠"], "attributes": {"color":"黑色","material":"PC阻燃","style":"商务"}, "color": (35, 35, 38)},
    {"title": "Anker 三合一磁吸无线充电器 iPhone/Apple Watch/AirPods", "category": "充电器", "brand": "Anker", "keywords": ["三合一","磁吸","无线充电","苹果全家桶"], "attributes": {"color":"白色","material":"PC+铝合金","style":"桌面美学"}, "color": (230, 230, 235)},
    # === 手表表带 (6条) ===
    {"title": "Apple Watch 不锈钢金属表带 磁吸蝴蝶扣 商务钢带 42/44/45mm通用", "category": "手表表带", "brand": "Puro", "keywords": ["不锈钢","磁吸","蝴蝶扣","商务","通用"], "attributes": {"color":"银色","material":"316L不锈钢","style":"商务经典"}, "color": (200, 200, 205)},
    {"title": "Apple Watch 编织尼龙回环表带 透气运动魔术贴 38/40/41mm", "category": "手表表带", "brand": "Apple", "keywords": ["编织","尼龙","回环","透气","运动"], "attributes": {"color":"彩虹色","material":"尼龙编织","style":"运动休闲"}, "color": (80, 60, 120)},
    {"title": "华为Watch GT 真皮表带 荔枝纹牛皮 蝴蝶扣 22mm通用", "category": "手表表带", "brand": "华为", "keywords": ["真皮","荔枝纹","蝴蝶扣","22mm"], "attributes": {"color":"棕色","material":"头层牛皮","style":"商务经典"}, "color": (120, 80, 50)},
    {"title": "Apple Watch 米兰尼斯金属表带 磁吸 超薄编织 38-45mm通用", "category": "手表表带", "brand": "Tocol", "keywords": ["米兰尼斯","金属编织","磁吸","超薄"], "attributes": {"color":"黑色","material":"不锈钢编织","style":"优雅时尚"}, "color": (50, 50, 55)},
    {"title": "小米手环8 Pro 快拆硅胶表带 亲肤透气 多色可选", "category": "手表表带", "brand": "小米", "keywords": ["硅胶","快拆","亲肤","透气","多色"], "attributes": {"color":"午夜蓝","material":"液态硅胶","style":"运动活力"}, "color": (20, 50, 120)},
    {"title": "三星Galaxy Watch 皮革表带 复古做旧 手工缝线 20mm通用", "category": "手表表带", "brand": "Barton", "keywords": ["皮革","复古","做旧","手工缝线","通用"], "attributes": {"color":"深棕色","material":"植鞣牛皮","style":"复古手工"}, "color": (100, 65, 35)},
    # === 手机支架 (6条) ===
    {"title": "车载手机支架 磁吸 MagSafe 出风口 360°旋转 稳固不晃", "category": "手机支架", "brand": "Baseus", "keywords": ["车载","磁吸","MagSafe","出风口","360旋转"], "attributes": {"color":"黑色","material":"铝合金+硅胶","style":"车载实用"}, "color": (35, 35, 40)},
    {"title": "桌面手机支架 铝合金 可折叠 角度可调 iPad/手机通用", "category": "手机支架", "brand": "绿联", "keywords": ["桌面","铝合金","可折叠","角度可调","通用"], "attributes": {"color":"深空灰","material":"铝合金","style":"极简桌面"}, "color": (70, 70, 75)},
    {"title": "磁吸指环支架 手机扣 轻薄 无线充电兼容 MagSafe", "category": "手机支架", "brand": "NILLKIN", "keywords": ["磁吸","指环","轻薄","无线充电","MagSafe"], "attributes": {"color":"钛灰色","material":"金属+PC","style":"极简实用"}, "color": (120, 125, 130)},
    {"title": "环形手机支架 粘贴式 360°旋转 指环扣 超薄 通用型", "category": "手机支架", "brand": "Ringke", "keywords": ["环形","粘贴式","360旋转","超薄","通用"], "attributes": {"color":"透明","material":"PC塑料","style":"简约实用"}, "color": (210, 210, 215)},
    {"title": "多功能桌面手机支架 带充电口 可升降 直播追剧 稳固", "category": "手机支架", "brand": "绿联", "keywords": ["桌面","充电口","升降","直播","追剧"], "attributes": {"color":"白色","material":"ABS+硅胶","style":"多功能实用"}, "color": (240, 240, 245)},
    {"title": "磁吸车载手机支架 MagSafe 特斯拉/理想专用 不挡出风口", "category": "手机支架", "brand": "Spigen", "keywords": ["车载","磁吸","MagSafe","特斯拉","不挡出风口"], "attributes": {"color":"黑色磨砂","material":"铝合金+强力磁铁","style":"车载专用"}, "color": (40, 40, 42)},
]


class KnowledgeBaseService:
    """知识库管理 + 种子数据生成。"""

    def __init__(
        self,
        db: AsyncSession,
        encoder: ChineseCLIPEncoder,
        vector_store: VectorStore,
    ):
        self.db = db
        self.encoder = encoder
        self.vector_store = vector_store
        self.settings = get_settings()

    # ── 种子数据生成 ──────────────────────────────────────

    async def seed_knowledge_base(self, force: bool = False) -> dict:
        """
        生成种子知识库数据。

        流程:
        1. 用 Pillow 为每条产品创建合成图片
        2. 用 Chinese-CLIP 编码图片 → 512维嵌入
        3. 写入 ChromaDB + SQLite

        Args:
            force: 是否强制重新生成（清空旧数据）

        Returns:
            {"created": N, "skipped": M, "total": T}
        """
        # 检查是否已生成
        existing = await self.db.execute(
            select(func.count()).select_from(ProductKnowledgeBase)
            .where(ProductKnowledgeBase.source == "seed")
        )
        existing_count = existing.scalar() or 0
        if existing_count > 0 and not force:
            logger.info("种子数据已存在 (%d 条)，跳过生成", existing_count)
            return {"created": 0, "skipped": existing_count, "total": existing_count}

        if force:
            # 清空旧种子数据
            from sqlalchemy import delete as sqla_delete
            await self.db.execute(
                sqla_delete(ProductKnowledgeBase).where(
                    ProductKnowledgeBase.source == "seed"
                )
            )
            self.vector_store.delete_by_filter({"source": "seed"})
            await self.db.commit()

        created = 0
        seed_dir = self.settings.SEED_DIR
        seed_dir.mkdir(parents=True, exist_ok=True)

        for i, product in enumerate(SEED_PRODUCTS):
            try:
                await self._create_seed_entry(product, i, seed_dir)
                created += 1
            except Exception as e:
                logger.error("种子条目 %d 创建失败: %s", i, e)

        await self.db.commit()

        logger.info("种子数据生成完成: %d/%d 条", created, len(SEED_PRODUCTS))
        return {"created": created, "skipped": 0, "total": len(SEED_PRODUCTS)}

    async def _create_seed_entry(
        self,
        product: dict,
        index: int,
        seed_dir: Path,
    ) -> None:
        """创建单条种子数据：图片 + 嵌入 + DB 记录。"""
        # 1. 创建合成图片
        img = self._create_synthetic_image(
            text=product["category"],
            bg_color=product["color"],
            size=(224, 224),
        )
        image_filename = f"seed_{index:03d}_{uuid.uuid4().hex[:8]}.jpg"
        image_path = seed_dir / image_filename
        img.save(image_path, format="JPEG", quality=85)

        # 2. CLIP 编码
        embedding = self.encoder.encode_image(img)

        # 3. 写入 ChromaDB
        doc_id = f"kb_seed_{index:03d}"
        metadata = {
            "doc_type": "product_kb",
            "sql_id": 0,  # 先占位，下面更新
            "title": product["title"],
            "category": product["category"],
            "brand": product["brand"],
            "attributes_json": json.dumps(product["attributes"], ensure_ascii=False),
            "keywords_json": json.dumps(product["keywords"], ensure_ascii=False),
            "image_path": str(image_path),
            "source": "seed",
        }
        self.vector_store.add_embedding(
            doc_id=doc_id,
            embedding=embedding,
            metadata=metadata,
        )

        # 4. 写入 SQLite
        record = ProductKnowledgeBase(
            title=product["title"],
            category=product["category"],
            brand=product["brand"],
            keywords_json=json.dumps(product["keywords"], ensure_ascii=False),
            attributes_json=json.dumps(product["attributes"], ensure_ascii=False),
            image_path=str(image_path),
            embedding_id=doc_id,
            source="seed",
        )
        self.db.add(record)
        await self.db.flush()  # 获取自增 ID
        record_id = record.id

        # 5. 更新 ChromaDB 元数据中的 sql_id（upsert：delete + re-add）
        metadata["sql_id"] = record_id
        self.vector_store.upsert_embedding(
            doc_id=doc_id,
            embedding=embedding,
            metadata=metadata,
        )

    # ── 批量导入（从外部产品目录）──────────────────────────

    async def import_products(
        self,
        products: list[dict],
        source: str = "import",
        dedup_threshold: float = 0.85,
    ) -> dict:
        """
        批量导入外部产品数据到知识库（带去重）。

        实际场景中商品数量巨大，不可能全量入库。入库前先用 CLIP 检索
        知识库中最相似的商品：相似度 > dedup_threshold 说明库里已有类似
        商品可作参考，跳过不入；低相似度说明是"新面孔"，值得入库。

        Args:
            products: [
                {
                    "title": "iPhone 15 Pro 透明防摔手机壳",
                    "category": "手机壳",
                    "brand": "Baseus",
                    "keywords": ["防摔", "透明"],
                    "attributes": {"color": "透明"},
                    "image_path": "/data/img.jpg",  # 可选
                }
            ]
            source: 来源标签
            dedup_threshold: 去重阈值。最相似商品相似度超过此值则跳过（0-1）

        Returns:
            {"imported": N, "duplicates": D, "skipped": S, "total": T}
        """
        imported = 0
        duplicates = 0
        skipped = 0

        for i, product in enumerate(products):
            title = product.get("title", "").strip()
            category = product.get("category", "").strip()
            if not title or not category:
                skipped += 1
                continue

            try:
                # 1. 加载图片 + CLIP 编码
                image_path = product.get("image_path", "")
                pil_image = None
                if image_path and Path(image_path).exists():
                    pil_image = Image.open(image_path).convert("RGB")

                if pil_image:
                    embedding = self.encoder.encode_image(pil_image)
                else:
                    embedding = self.encoder.encode_text(title)

                # 2. 去重检查 — 库里有没有类似的？
                if self.vector_store.count() > 0:
                    existing = self.vector_store.search_by_embedding(
                        embedding, top_k=1,
                        where_filter={"doc_type": "product_kb"},
                    )
                    if existing and existing[0].similarity > dedup_threshold:
                        logger.debug(
                            "去重跳过: '%s' — 已有相似(%.2f): %s",
                            title[:40], existing[0].similarity,
                            existing[0].metadata.get("title", "")[:40],
                        )
                        duplicates += 1
                        continue

                # 3. 是新品 — 写入 ChromaDB + SQLite
                doc_id = f"kb_{source}_{uuid.uuid4().hex[:12]}"
                metadata = {
                    "doc_type": "product_kb",
                    "sql_id": 0,
                    "title": title,
                    "category": category,
                    "brand": product.get("brand", ""),
                    "attributes_json": json.dumps(product.get("attributes", {}), ensure_ascii=False),
                    "keywords_json": json.dumps(product.get("keywords", []), ensure_ascii=False),
                    "image_path": image_path,
                    "source": source,
                }
                self.vector_store.add_embedding(doc_id=doc_id, embedding=embedding, metadata=metadata)

                record = ProductKnowledgeBase(
                    title=title, category=category,
                    brand=product.get("brand"),
                    keywords_json=json.dumps(product.get("keywords", []), ensure_ascii=False),
                    attributes_json=json.dumps(product.get("attributes", {}), ensure_ascii=False),
                    image_path=image_path, embedding_id=doc_id, source=source,
                )
                self.db.add(record)
                await self.db.flush()

                metadata["sql_id"] = record.id
                self.vector_store.upsert_embedding(doc_id=doc_id, embedding=embedding, metadata=metadata)
                imported += 1
            except Exception as e:
                logger.error("导入条目 %d 失败: %s", i, e)
                skipped += 1

        await self.db.commit()
        logger.info(
            "批量导入完成: 入库 %d, 去重跳过 %d, 错误跳过 %d / 共 %d",
            imported, duplicates, skipped, len(products),
        )
        return {
            "imported": imported,
            "duplicates": duplicates,
            "skipped": skipped,
            "total": len(products),
        }

    # ── 合成图片生成 ──────────────────────────────────────

    @staticmethod
    def _create_synthetic_image(
        text: str,
        bg_color: tuple,
        size: tuple = (224, 224),
    ) -> Image.Image:
        """
        用 Pillow 生成合成商品图片。

        设计：纯色背景 + 圆角矩形模拟产品轮廓 + 文字标签
        确保同类目产品在视觉上有一定区分度（通过颜色）。
        """
        img = Image.new("RGB", size, color=(255, 255, 255))
        draw = ImageDraw.Draw(img)

        # 背景圆角矩形（模拟产品主体）
        margin = 30
        draw.rounded_rectangle(
            [margin, margin, size[0] - margin, size[1] - margin],
            radius=20,
            fill=bg_color,
            outline=(180, 180, 180),
            width=2,
        )

        # 内部细节矩形（模拟产品特征）
        inner_margin = 60
        lighter = tuple(min(c + 40, 255) for c in bg_color)
        draw.rounded_rectangle(
            [inner_margin, inner_margin, size[0] - inner_margin, size[1] - inner_margin],
            radius=12,
            fill=lighter,
            outline=(200, 200, 200),
            width=1,
        )

        # 文字标签
        text_x = size[0] // 2
        text_y = size[1] // 2
        try:
            # 跨平台中文字体路径（Linux Docker → macOS → Windows）
            font_paths = [
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",   # Debian/Ubuntu
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",   # Alpine
                "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",        # CentOS/RHEL
                "/System/Library/Fonts/PingFang.ttc",                        # macOS
                "C:/Windows/Fonts/msyh.ttc",                                 # Windows 微软雅黑
                "C:/Windows/Fonts/simhei.ttf",                               # Windows 黑体
                "C:/Windows/Fonts/simsun.ttc",                               # Windows 宋体
            ]
            font = None
            for fp in font_paths:
                if Path(fp).exists():
                    font = ImageFont.truetype(fp, size=28)
                    break
            if font is None:
                font = ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()

        # 文字阴影效果
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((text_x - tw//2 + 1, text_y - th//2 + 1), text, fill=(0, 0, 0, 80), font=font)
        draw.text((text_x - tw//2, text_y - th//2), text, fill=(255, 255, 255), font=font)

        return img
