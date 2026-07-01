"""
共享质量评分工具函数

将 CLIP 余弦相似度映射到人类可理解的 0-100 分数。
title_service 和 smart pipeline 共用，确保评分口径一致。
"""

import math


def clip_cosine_to_score(cosine_sim: float) -> float:
    """
    将 [-1, 1] 范围的余弦相似度映射到 0-100 分。

    使用缩放 sigmoid 函数：
        score = 100 / (1 + exp(-k * (cos_sim - center)))

    CLIP 空间中正样本相似度通常在 [0.15, 0.45] 区间，
    center=0.2, k=12 使得：
        - cos_sim >= 0.35 → ≥ 85 分（优秀匹配）
        - cos_sim >= 0.25 → ≥ 70 分（良好匹配）
        - cos_sim >= 0.15 → ≥ 50 分（一般）
        - cos_sim <  0.15 → < 50 分（较差）
    """
    k = 12.0
    center = 0.2
    score = 100.0 / (1.0 + math.exp(-k * (cosine_sim - center)))
    return round(score, 1)


def clip_score_label(cosine_sim: float) -> str:
    """根据余弦相似度返回中文评级标签。"""
    if cosine_sim >= 0.35:
        return "优秀匹配"
    elif cosine_sim >= 0.25:
        return "良好匹配"
    elif cosine_sim >= 0.15:
        return "一般"
    else:
        return "较差"


def compute_claim_health(claims: list[dict]) -> dict:
    """
    计算声称健康度。

    健康标题 = 声称要么被图片证实(matched)要么坦诚不确定(uncertain)，
    不应有矛盾(mismatched)。

    Returns:
        {"claim_health": float, "matched": int, "mismatched": int, "uncertain": int}
    """
    if not claims:
        return {"claim_health": 50.0, "matched": 0, "mismatched": 0, "uncertain": 0}

    total = len(claims)
    matched = sum(1 for c in claims if c.get("verdict") == "matched")
    mismatched = sum(1 for c in claims if c.get("verdict") == "mismatched")
    uncertain = sum(1 for c in claims if c.get("verdict") == "uncertain")
    # matched得满分, uncertain得一半, mismatched得零
    health = round(100 * (matched + 0.5 * uncertain) / total, 1)

    return {
        "claim_health": health,
        "matched": matched,
        "mismatched": mismatched,
        "uncertain": uncertain,
    }


def overall_score_label(score: float) -> str:
    """综合评分标签。"""
    if score >= 85:
        return "优秀"
    elif score >= 70:
        return "良好"
    elif score >= 50:
        return "一般"
    else:
        return "需改进"


def compute_overall_score(clip_match: float, claim_health: float) -> float:
    """
    综合评分：CLIP匹配占40% + 声称健康占60%。

    声称健康权重大于CLIP，因为细粒度验证比全局模糊匹配更可靠。
    """
    return round(0.4 * clip_match + 0.6 * claim_health, 1)
