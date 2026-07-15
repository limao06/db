import unittest

from app import app


class HtmlExportReportTest(unittest.TestCase):
    def test_export_html_syncs_rule_table_display(self):
        payload = {
            "market": {"total_listings": 1, "total_sales": 100, "avg_sales_per_sku": 100, "avg_price": 20},
            "visuals": {"bubbles": [{"name": "Dino Train", "brand": "BrandA", "price": 20, "sales": 100}]},
            "module_insights": {
                "theme_price": {
                    "title": "主题 × 售价区间布局",
                    "group_fields": ["主题", "售价区间"],
                    "detail_rows": [
                        {
                            "group_1": "恐龙",
                            "group_2": "20-30",
                            "opportunity_score": 88,
                            "score_breakdown": {"text": "百分位贡献：上架32 + 月销24 + 售价18 + ASIN8"},
                            "asin_count": 1,
                            "total_sales": 100,
                            "sales_ratio": 100,
                            "avg_sales": 100,
                            "total_revenue": 2000,
                            "avg_price": 20,
                            "avg_days": 90,
                        }
                    ],
                }
            },
            "module_order": ["theme_price"],
        }

        with app.test_client() as client:
            response = client.post("/api/export/html", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content_type, "text/html; charset=utf-8")
        html = response.data.decode("utf-8")
        self.assertIn("重点机会", html)
        self.assertIn("scoreText", html)
        self.assertNotIn("confidence-pill", html)
        self.assertNotIn("置信度", html)
        self.assertNotIn("百分位贡献：", html)


if __name__ == "__main__":
    unittest.main()
