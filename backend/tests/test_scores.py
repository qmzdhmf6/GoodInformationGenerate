"""
单元测试：质量评分工具函数 (app/utils/scores.py)

纯函数测试，无需任何外部依赖。
"""

import pytest
from app.utils.scores import (
    clip_cosine_to_score,
    clip_score_label,
    compute_claim_health,
    compute_overall_score,
    overall_score_label,
)


class TestClipCosineToScore:
    """CLIP 余弦相似度 → 0-100 分映射"""

    @pytest.mark.parametrize("cos_sim,expected_min,expected_max", [
        (0.40, 90, 96),   # 高相似 → 高分
        (0.35, 83, 88),   # 优秀匹配阈值
        (0.30, 76, 82),   # 中高段
        (0.25, 64, 72),   # 良好匹配阈值
        (0.20, 48, 52),   # 中心点
        (0.15, 33, 40),   # 一般匹配阈值
        (0.10, 21, 28),   # 偏低
        (0.05, 12, 20),   # 较低
        (0.00, 8, 14),    # 零相似
    ])
    def test_score_range(self, cos_sim, expected_min, expected_max):
        """验证 sigmoid 映射在合理范围内。"""
        score = clip_cosine_to_score(cos_sim)
        assert expected_min <= score <= expected_max, \
            f"cos_sim={cos_sim} → score={score}, 期望在 [{expected_min}, {expected_max}]"

    def test_monotonic_increasing(self):
        """分数应随相似度单调递增。"""
        cos_vals = [-0.1, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
        scores = [clip_cosine_to_score(c) for c in cos_vals]
        for i in range(len(scores) - 1):
            assert scores[i] <= scores[i + 1], \
                f"cos={cos_vals[i]}→{scores[i]} 应 ≤ cos={cos_vals[i+1]}→{scores[i+1]}"

    def test_extreme_values(self):
        """极端值不崩溃。"""
        assert clip_cosine_to_score(-1.0) < 1.0      # 完全不相似 ≈ 0分
        assert clip_cosine_to_score(1.0) > 99.0       # 完全相同 ≈ 100分
        assert isinstance(clip_cosine_to_score(0.3), (int, float))


class TestClipScoreLabel:
    """CLIP 评分中文标签"""

    @pytest.mark.parametrize("cos_sim,expected_label", [
        (0.50, "优秀匹配"),
        (0.40, "优秀匹配"),
        (0.35, "优秀匹配"),  # 边界值
        (0.34, "良好匹配"),
        (0.30, "良好匹配"),
        (0.25, "良好匹配"),  # 边界值
        (0.24, "一般"),
        (0.20, "一般"),
        (0.15, "一般"),      # 边界值
        (0.14, "较差"),
        (0.05, "较差"),
        (-0.10, "较差"),
    ])
    def test_labels(self, cos_sim, expected_label):
        """验证四个评级边界。"""
        assert clip_score_label(cos_sim) == expected_label


class TestClaimHealth:
    """声称健康度计算"""

    def test_empty_claims(self):
        """空声称列表 → 默认 50 分。"""
        result = compute_claim_health([])
        assert result["claim_health"] == 50.0
        assert result["matched"] == 0
        assert result["mismatched"] == 0
        assert result["uncertain"] == 0

    def test_all_matched(self):
        """全部匹配 → 满分。"""
        claims = [
            {"verdict": "matched"},
            {"verdict": "matched"},
            {"verdict": "matched"},
        ]
        result = compute_claim_health(claims)
        assert result["claim_health"] == 100.0
        assert result["matched"] == 3
        assert result["mismatched"] == 0

    def test_all_mismatched(self):
        """全部矛盾 → 零分。"""
        claims = [
            {"verdict": "mismatched"},
            {"verdict": "mismatched"},
        ]
        result = compute_claim_health(claims)
        assert result["claim_health"] == 0.0
        assert result["mismatched"] == 2

    def test_all_uncertain(self):
        """全部不确定 → 50 分（一半权重）。"""
        claims = [
            {"verdict": "uncertain"},
            {"verdict": "uncertain"},
        ]
        result = compute_claim_health(claims)
        assert result["claim_health"] == 50.0
        assert result["uncertain"] == 2

    def test_mixed(self):
        """混合场景。"""
        claims = [
            {"verdict": "matched"},     # 满分
            {"verdict": "matched"},     # 满分
            {"verdict": "uncertain"},   # 半分
            {"verdict": "mismatched"},  # 零分
        ]
        result = compute_claim_health(claims)
        # matched=2, uncertain=1, mismatched=1, total=4
        # health = 100 * (2 + 0.5*1) / 4 = 100 * 2.5 / 4 = 62.5
        assert result["claim_health"] == 62.5
        assert result["matched"] == 2
        assert result["uncertain"] == 1
        assert result["mismatched"] == 1

    def test_missing_verdict_field(self):
        """缺失 verdict 字段的 claim 不计入任何类别。"""
        claims = [
            {"verdict": "matched"},
            {"foo": "bar"},  # 无 verdict
        ]
        result = compute_claim_health(claims)
        # total=2, matched=1, health=100*1/2=50
        assert result["matched"] == 1
        assert result["claim_health"] == 50.0


class TestOverallScore:
    """综合评分"""

    def test_perfect(self):
        """两类都满分 → 满分。"""
        assert compute_overall_score(100.0, 100.0) == 100.0

    def test_zero(self):
        """两类都零分 → 零分。"""
        assert compute_overall_score(0.0, 0.0) == 0.0

    def test_weighted_mix(self):
        """加权混合：CLIP 80分 + 健康 50分 → 0.4*80 + 0.6*50 = 62.0"""
        score = compute_overall_score(80.0, 50.0)
        expected = round(0.4 * 80 + 0.6 * 50, 1)  # 62.0
        assert score == expected
        assert score == 62.0


class TestOverallScoreLabel:
    """综合评分标签"""

    @pytest.mark.parametrize("score,expected", [
        (95, "优秀"),
        (85, "优秀"),
        (84, "良好"),
        (75, "良好"),
        (70, "良好"),
        (69, "一般"),
        (55, "一般"),
        (50, "一般"),
        (49, "需改进"),
        (10, "需改进"),
        (0, "需改进"),
    ])
    def test_labels(self, score, expected):
        assert overall_score_label(score) == expected
