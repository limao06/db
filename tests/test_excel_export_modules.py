import io
import unittest

import openpyxl

from app import app


class ExcelExportModulesTest(unittest.TestCase):
    def test_export_excel_consolidates_multi_dimension_modules(self):
        payload = {
            "recommendations": [],
            "dimensions": {},
            "module_insights": {
                "theme_price": {
                    "title": "主题 × 售价区间布局",
                    "group_fields": ["主题", "售价区间"],
                    "detail_rows": [
                        {
                            "group_1": "恐龙",
                            "group_2": "50以上",
                            "opportunity_score": 82.5,
                            "score_breakdown": {"text": "百分位贡献：上架32 + 月销24 + 售价18 + ASIN8"},
                            "asin_count": 3,
                            "total_sales": 1200,
                            "sales_ratio": 12.5,
                            "avg_sales": 400,
                            "total_revenue": 72000,
                            "avg_price": 59.99,
                            "avg_days": 80,
                            "representative_product": {"asin": "B001", "name": "Dino Train"},
                        }
                    ],
                },
                "brand_layout": {
                    "title": "品牌 × 售价区间 × 功能布局",
                    "group_fields": ["品牌", "售价区间", "功能"],
                    "detail_rows": [
                        {
                            "group_1": "BrandA",
                            "group_2": "30-50",
                            "group_3": "拼搭构建",
                            "opportunity_score": 71,
                            "score_breakdown": {"text": "百分位贡献：上架28 + 月销20 + 售价16 + ASIN7"},
                            "asin_count": 5,
                            "total_sales": 2000,
                            "sales_ratio": 21,
                            "avg_sales": 400,
                            "total_revenue": 80000,
                            "avg_price": 40,
                            "avg_days": 120,
                        }
                    ],
                },
            },
            "module_order": ["theme_price", "brand_layout"],
        }

        with app.test_client() as client:
            response = client.post("/api/export/excel", json=payload)

        self.assertEqual(response.status_code, 200)
        workbook = openpyxl.load_workbook(io.BytesIO(response.data), data_only=True)
        self.assertEqual(workbook.sheetnames, ["蓝海机会推荐", "大盘与单维分析", "多维规则透视"])
        ws = workbook["多维规则透视"]
        self.assertEqual(ws["A1"].value, "主题 × 售价区间布局")
        self.assertEqual(ws["B2"].value, "主题")
        self.assertEqual(ws["C2"].value, "售价区间")
        self.assertEqual(ws["B3"].value, "恐龙")
        self.assertEqual(ws["B4"].value, "50以上")
        self.assertEqual(ws["C4"].value, "恐龙 汇总")
        self.assertEqual(ws["A4"].value, "值")
        self.assertEqual(ws["A5"].value, "ASIN数量")
        self.assertEqual(ws["B5"].value, 3)
        self.assertEqual(ws["C5"].value, 3)
        titles = [cell.value for cell in ws["A"] if cell.value]
        self.assertIn("品牌 × 售价区间 × 功能布局", titles)


if __name__ == "__main__":
    unittest.main()
