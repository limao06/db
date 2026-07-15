import unittest

from services.analysis_rule_service import (
    confidence_from_sample,
    normalize_rule_trim,
    normalize_rule_weights,
    score_rows,
)


class AnalysisRuleServiceTest(unittest.TestCase):
    def test_score_rows_uses_percentile_scores_after_p5_p95_clipping(self):
        rows = [
            {"name": "old_dense", "avg_days": 900, "avg_sales": 30, "avg_price": 20, "asin_count": 80},
            {"name": "new_sparse", "avg_days": 20, "avg_sales": 90, "avg_price": 50, "asin_count": 5},
            {"name": "new_price_outlier", "avg_days": 22, "avg_sales": 88, "avg_price": 9999, "asin_count": 6},
            {"name": "middle", "avg_days": 120, "avg_sales": 60, "avg_price": 35, "asin_count": 20},
        ]

        scored = score_rows(rows, normalize_rule_weights({})["weights"], None)

        self.assertEqual(scored[0]["name"], "new_sparse")
        self.assertEqual(scored[1]["name"], "new_price_outlier")
        self.assertLess(scored[1]["opportunity_score"] - scored[0]["opportunity_score"], 1)
        self.assertEqual(scored[0]["score_breakdown"]["method"], "P5-P95截尾 + 百分位排名 + 固定权重加权")
        self.assertEqual(scored[0]["score_breakdown"]["trim"], {"lower": 5, "upper": 95})
        for row in scored:
            components = row["score_breakdown"]["components"]
            self.assertTrue(all(0 <= value <= 100 for value in components.values()))
            self.assertIn("百分位", row["score_breakdown"]["text"])

    def test_trim_percentiles_can_be_customized(self):
        rows = [
            {"name": "a", "avg_days": 10, "avg_sales": 10, "avg_price": 10, "asin_count": 10},
            {"name": "b", "avg_days": 20, "avg_sales": 20, "avg_price": 20, "asin_count": 20},
            {"name": "c", "avg_days": 30, "avg_sales": 30, "avg_price": 30, "asin_count": 30},
        ]

        trim = normalize_rule_trim({"lower": 10, "upper": 90})
        scored = score_rows(rows, normalize_rule_weights({})["weights"], None, trim)

        self.assertEqual(trim["lower"], 10)
        self.assertEqual(trim["upper"], 90)
        self.assertIn("P10-P90", trim["label"])
        self.assertEqual(scored[0]["score_breakdown"]["trim"], {"lower": 10, "upper": 90})
        self.assertEqual(scored[0]["score_breakdown"]["method"], "P10-P90截尾 + 百分位排名 + 固定权重加权")

    def test_confidence_is_based_on_sample_size_and_independent_from_opportunity_score(self):
        low = confidence_from_sample(1)
        high = confidence_from_sample(8)

        self.assertEqual(low["level"], "低")
        self.assertEqual(high["level"], "高")
        self.assertIn("不参与机会分", high["text"])


if __name__ == "__main__":
    unittest.main()
