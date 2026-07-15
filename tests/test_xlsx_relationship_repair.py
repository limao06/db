import os
import tempfile
import unittest
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.drawing.image import Image
from PIL import Image as PILImage

from labeling.excel import parse_excel_info
from labeling.xlsx_images import repair_xlsx_relationship_targets


class XlsxRelationshipRepairTest(unittest.TestCase):
    def test_repairs_broken_sheet_drawing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            image_path = tmp_path / "thumb.png"
            PILImage.new("RGB", (8, 8), color=(255, 0, 0)).save(image_path)

            workbook_path = tmp_path / "with_image.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws["A1"] = "标题"
            ws["A2"] = "商品"
            ws.add_image(Image(str(image_path)), "B2")
            wb.save(workbook_path)
            wb.close()

            broken_path = tmp_path / "broken.xlsx"
            with zipfile.ZipFile(workbook_path, "r") as src, zipfile.ZipFile(broken_path, "w", zipfile.ZIP_DEFLATED) as dst:
                for name in src.namelist():
                    data = src.read(name)
                    if name == "xl/worksheets/_rels/sheet1.xml.rels":
                        data = data.replace(b"/xl/drawings/drawing1.xml", b"../drawings/drawing1l.xml")
                    dst.writestr(name, data)

            with zipfile.ZipFile(broken_path, "r") as zf:
                self.assertIn(b"../drawings/drawing1l.xml", zf.read("xl/worksheets/_rels/sheet1.xml.rels"))

            self.assertTrue(repair_xlsx_relationship_targets(str(broken_path)))

            with zipfile.ZipFile(broken_path, "r") as zf:
                rels = zf.read("xl/worksheets/_rels/sheet1.xml.rels")
                self.assertIn(b"../drawings/drawing1.xml", rels)
                self.assertNotIn(b"../drawings/drawing1l.xml", rels)

            repaired = openpyxl.load_workbook(broken_path)
            try:
                self.assertEqual(len(repaired.active._images), 1)
            finally:
                repaired.close()

    def test_parse_excel_info_repairs_internal_drawing_marked_as_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            image_path = tmp_path / "thumb.png"
            PILImage.new("RGB", (8, 8), color=(255, 0, 0)).save(image_path)

            workbook_path = tmp_path / "with_image.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws["A1"] = "标题"
            ws["A2"] = "商品"
            ws.add_image(Image(str(image_path)), "B2")
            wb.save(workbook_path)
            wb.close()

            external_drawing_path = tmp_path / "external_drawing.xlsx"
            with zipfile.ZipFile(workbook_path, "r") as src, zipfile.ZipFile(external_drawing_path, "w", zipfile.ZIP_DEFLATED) as dst:
                for name in src.namelist():
                    data = src.read(name)
                    if name == "xl/worksheets/_rels/sheet1.xml.rels":
                        data = data.replace(
                            b'Target="/xl/drawings/drawing1.xml"',
                            b'Target="../drawings/drawing1.xml" TargetMode="External"',
                        )
                    dst.writestr(name, data)

            info = None
            try:
                info = parse_excel_info(str(external_drawing_path))
            except KeyError:
                pass

            self.assertIsNotNone(info)
            self.assertEqual(info["columns"], ["标题"])

            with zipfile.ZipFile(external_drawing_path, "r") as zf:
                rels = zf.read("xl/worksheets/_rels/sheet1.xml.rels")
                self.assertNotIn(b'TargetMode="External"', rels)


if __name__ == "__main__":
    unittest.main()
