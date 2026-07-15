"""Excel parsing, image extraction, and output-column helpers."""

import base64
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional
from urllib.request import Request, urlopen

import openpyxl
import pandas as pd

from .xlsx_images import repair_xlsx_relationship_targets

IMAGE_URL_RE = re.compile(r"^https?://.+\.(?:png|jpe?g|gif|webp|bmp)(?:[?#].*)?$", re.I)

def parse_excel_info(filepath: str):
    """
    解析 Excel 文件，返回列名列表、总行数、是否含图片、图片列列表。
    """
    ext = filepath.rsplit(".", 1)[-1].lower() if "." in filepath else ""
    if ext in ("xls", "csv"):
        if ext == "csv":
            df = pd.read_csv(filepath, dtype=str, nrows=5000)
        else:
            try:
                df = pd.read_excel(filepath, dtype=str)
            except ImportError as e:
                raise RuntimeError("当前环境缺少 xlrd，无法解析 .xls 文件，请安装依赖或另存为 .xlsx 后上传") from e
        columns = [str(c) if c is not None else f"列{i + 1}" for i, c in enumerate(df.columns)]
        return {
            "columns": columns,
            "total_rows": len(df),
            "has_images": False,
            "image_columns": [],
        }

    if ext == "xlsx":
        repair_xlsx_relationship_targets(filepath)

    wb = openpyxl.load_workbook(filepath)
    ws = wb.active

    # 获取列名（第一行）
    columns = []
    for cell in ws[1]:
        columns.append(str(cell.value) if cell.value is not None else f"列{cell.column}")

    total_rows = ws.max_row - 1  # 减去表头

    # 检测图片列
    image_columns = []
    has_images = False
    if ws._images:
        has_images = True
        image_col_indices = set()
        for img in ws._images:
            try:
                col_idx = img.anchor._from.col
                image_col_indices.add(col_idx)
            except Exception:
                pass
        for col_idx in image_col_indices:
            if col_idx < len(columns):
                image_columns.append(columns[col_idx])

    wb.close()
    return {
        "columns": columns,
        "total_rows": total_rows,
        "has_images": has_images,
        "image_columns": image_columns,
    }

def extract_cell_image(ws, row: int, col: int) -> Optional[str]:
    """
    提取指定单元格的图片，返回 base64 字符串。
    row, col 均为 0-indexed（数据区域，不含表头）。
    实际 Excel 行 = row + 2（1-indexed + 表头），列 = col。
    """
    target_row = row + 1  # 0-indexed in anchor
    target_col = col

    for img in ws._images:
        try:
            img_row = img.anchor._from.row
            img_col = img.anchor._from.col
            if img_row == target_row and img_col == target_col:
                img_data = read_image_bytes(img)
                b64 = base64.b64encode(img_data).decode("utf-8")
                return b64
        except Exception:
            continue
    return None

import io as _io


class _SafeBytesIO(_io.BytesIO):
    """BytesIO that survives close() — openpyxl _data() calls fp.close()
    which would destroy a normal BytesIO.  This wrapper ignores close()
    and seeks to 0 instead, so the image data is always re-readable."""

    def close(self):
        self.seek(0)


def read_image_bytes(img) -> bytes:
    """
    安全读取 openpyxl 图片字节，并用 _SafeBytesIO 替换 ref，
    防止后续 wb.save() 调用 img._data() 时关闭内部流导致图片丢失。

    背景：openpyxl 的 writer 在保存时会调用 img._data()，而 _data()
    会执行 fp.close() 关闭 img.ref 这个 BytesIO。此后该图片的 ref 即
    处于 closed 状态，再次读取或二次保存就会丢失图片。
    通过用 _SafeBytesIO（close 无效化）替换 ref，每次 _data() 尝试
    关闭的都是安全副本，原始数据不受影响。
    """
    ref = getattr(img, "ref", None)

    if ref is not None:
        # 优先用 getvalue() —— 不会关闭流，也不会改变 position
        if hasattr(ref, "getvalue"):
            try:
                data = ref.getvalue()
            except (ValueError, OSError):
                # BytesIO closed by prior _data() call — last resort
                data = img._data()
        elif hasattr(ref, "read"):
            try:
                if hasattr(ref, "seek"):
                    ref.seek(0)
                data = ref.read()
            except Exception:
                data = img._data()
        else:
            data = img._data()
    else:
        data = img._data()

    # 用 _SafeBytesIO 替换 ref：后续 _data() / wb.save() 调用的 close()
    # 不会真正关闭流，数据始终保持可读。
    img.ref = _SafeBytesIO(data)

    return data


def shift_images_after_row_deletes(ws, deleted_excel_rows: list):
    """Keep embedded images aligned after deleting worksheet rows."""
    deleted_rows = sorted({row - 1 for row in deleted_excel_rows if row > 0})
    if not deleted_rows or not getattr(ws, "_images", None):
        return

    kept_images = []
    for img in ws._images:
        marker = getattr(img.anchor, "_from", None)
        if marker is None:
            kept_images.append(img)
            continue
        if marker.row in deleted_rows:
            continue
        shift = sum(1 for row in deleted_rows if row < marker.row)
        if shift:
            marker.row = max(0, marker.row - shift)
            to_marker = getattr(img.anchor, "to", None)
            if to_marker is not None:
                to_marker.row = max(0, to_marker.row - shift)
        kept_images.append(img)
    ws._images = kept_images


def shift_images_after_col_deletes(ws, deleted_excel_cols: list):
    """Keep embedded images aligned after deleting worksheet columns."""
    deleted_cols = sorted({col - 1 for col in deleted_excel_cols if col > 0})
    if not deleted_cols or not getattr(ws, "_images", None):
        return

    kept_images = []
    for img in ws._images:
        marker = getattr(img.anchor, "_from", None)
        if marker is None:
            kept_images.append(img)
            continue
        if marker.col in deleted_cols:
            continue
        shift = sum(1 for col in deleted_cols if col < marker.col)
        if shift:
            marker.col = max(0, marker.col - shift)
            to_marker = getattr(img.anchor, "to", None)
            if to_marker is not None:
                to_marker.col = max(0, to_marker.col - shift)
        kept_images.append(img)
    ws._images = kept_images


def shift_images_after_col_insert(ws, insert_excel_col: int, amount: int):
    """Keep embedded images aligned after inserting worksheet columns."""
    if amount <= 0 or not getattr(ws, "_images", None):
        return
    insert_col = insert_excel_col - 1
    for img in ws._images:
        marker = getattr(img.anchor, "_from", None)
        if marker is None:
            continue
        if marker.col >= insert_col:
            marker.col += amount
            to_marker = getattr(img.anchor, "to", None)
            if to_marker is not None:
                to_marker.col += amount

def get_header_columns(ws) -> list:
    """读取第一行表头，空表头按 Excel 列号生成占位名。"""
    columns = []
    for cell in ws[1]:
        columns.append(str(cell.value) if cell.value is not None else f"列{cell.column}")
    return columns


def is_image_url(value) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    return bool(IMAGE_URL_RE.match(text)) or (
        text.lower().startswith(("http://", "https://"))
        and any(host in text.lower() for host in ("images-", "m.media-amazon", "ssl-images-amazon"))
    )


def _download_image(url: str, timeout: int = 12) -> bytes:
    req = Request(str(url), headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=timeout) as response:
        content_type = response.headers.get("content-type", "").lower()
        data = response.read(8 * 1024 * 1024)
    if not content_type.startswith("image/") and not data[:4] in (b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\x89PNG"):
        raise ValueError("URL did not return an image")
    return data


def populate_picture_column_from_urls(ws, *, embed: bool = True, max_workers: int = 8) -> dict:
    """Fill an empty picture column from image URL columns.

    Some exported Amazon workbooks have no embedded XLSX images at all: the
    visible source is a URL column such as 商品主图, while 图片 is empty.  In that
    case zip-level media preservation cannot help, so we embed downloaded
    thumbnails.  Failed downloads fall back to Excel IMAGE() formulas.
    """
    headers = {
        str(cell.value).strip(): cell.column
        for cell in ws[1]
        if cell.value is not None and str(cell.value).strip()
    }
    picture_col = None
    for name in ("图片", "主图图片", "Image", "image"):
        if name in headers:
            picture_col = headers[name]
            break
    if not picture_col:
        return {"filled": 0, "picture_col": None, "source_col": None}

    source_col = None
    source_names = (
        "商品主图",
        "主图",
        "图片链接",
        "图片URL",
        "图片url",
        "Image URL",
        "image_url",
        "main_image",
        "thumbnail",
    )
    for name in source_names:
        if name in headers and headers[name] != picture_col:
            source_col = headers[name]
            break
    if not source_col:
        for header, col in headers.items():
            if col == picture_col:
                continue
            header_l = header.lower()
            if "image" in header_l or "img" in header_l or "图" in header:
                source_col = col
                break
    if not source_col:
        return {"filled": 0, "picture_col": picture_col, "source_col": None}

    targets = []
    formula_filled = 0
    for row_idx in range(2, ws.max_row + 1):
        pic_cell = ws.cell(row=row_idx, column=picture_col)
        if pic_cell.value not in (None, ""):
            continue
        url = ws.cell(row=row_idx, column=source_col).value
        if not is_image_url(url):
            continue
        targets.append((row_idx, str(url)))

    if not targets:
        return {"filled": 0, "embedded": 0, "formula": 0, "picture_col": picture_col, "source_col": source_col}

    embedded = 0
    failed_rows = []
    if embed:
        try:
            from openpyxl.drawing.image import Image
        except Exception:
            Image = None

        if Image is not None:
            downloads = {}
            with ThreadPoolExecutor(max_workers=max(1, min(max_workers, 12))) as executor:
                future_to_row = {
                    executor.submit(_download_image, url): (row_idx, url)
                    for row_idx, url in targets
                }
                for future in as_completed(future_to_row):
                    row_idx, url = future_to_row[future]
                    try:
                        downloads[row_idx] = future.result()
                    except Exception:
                        failed_rows.append((row_idx, url))

            for row_idx, url in targets:
                data = downloads.get(row_idx)
                if not data:
                    continue
                try:
                    img = Image(_SafeBytesIO(data))
                    img.ref = _SafeBytesIO(data)
                    if img.width and img.height:
                        original_width = img.width
                        original_height = img.height
                        img.height = 72
                        img.width = min(96, max(48, int(original_width * (72 / max(original_height, 1)))))
                    ws.add_image(img, ws.cell(row=row_idx, column=picture_col).coordinate)
                    embedded += 1
                except Exception:
                    failed_rows.append((row_idx, url))
        else:
            failed_rows = targets
    else:
        failed_rows = targets

    for row_idx, url in failed_rows:
        pic_cell = ws.cell(row=row_idx, column=picture_col)
        if pic_cell.value not in (None, ""):
            continue
        safe_url = str(url).replace('"', '""')
        pic_cell.value = f'=IMAGE("{safe_url}")'
        formula_filled += 1

    filled = embedded + formula_filled
    if filled:
        col_letter = openpyxl.utils.get_column_letter(picture_col)
        ws.column_dimensions[col_letter].width = max(ws.column_dimensions[col_letter].width or 0, 16)
        for row_idx in range(2, ws.max_row + 1):
            if ws.cell(row=row_idx, column=picture_col).value or any(target_row == row_idx for target_row, _ in targets):
                ws.row_dimensions[row_idx].height = max(ws.row_dimensions[row_idx].height or 0, 72)

    return {
        "filled": filled,
        "embedded": embedded,
        "formula": formula_filled,
        "picture_col": picture_col,
        "source_col": source_col,
    }

def ensure_label_columns(ws, label_cols: list, image_ops: Optional[dict] = None) -> dict:
    """
    确保标签列可写，返回 {标签名: Excel列号}。
    - 如果第一行已经存在全部标签列：复用原列，并清空旧打标内容，后续直接覆盖。
    - 如果没有完整标签列：先删除已有的同名残缺标签列，再在 A 列前插入完整标签列。
    """
    header_to_col = {
        str(cell.value).strip(): cell.column
        for cell in ws[1]
        if cell.value is not None and str(cell.value).strip()
    }

    has_all_label_cols = all(label in header_to_col for label in label_cols)

    if has_all_label_cols:
        label_col_indices = {label: header_to_col[label] for label in label_cols}
    else:
        # 删除已存在的同名标签列，避免局部旧列和 A:E 新列重复。
        cols_to_delete = sorted(
            {col for header, col in header_to_col.items() if header in label_cols},
            reverse=True,
        )
        for col in cols_to_delete:
            ws.delete_cols(col, 1)
        shift_images_after_col_deletes(ws, cols_to_delete)
        if image_ops is not None and cols_to_delete:
            image_ops.setdefault("col_deletes", []).extend(cols_to_delete)

        ws.insert_cols(1, len(label_cols))
        shift_images_after_col_insert(ws, 1, len(label_cols))
        if image_ops is not None and label_cols:
            image_ops.setdefault("col_inserts", []).append((1, len(label_cols)))
        label_col_indices = {}
        for offset, label in enumerate(label_cols, start=1):
            ws.cell(row=1, column=offset, value=label)
            label_col_indices[label] = offset

    for row_idx in range(2, ws.max_row + 1):
        for col_idx in label_col_indices.values():
            ws.cell(row=row_idx, column=col_idx, value="")

    return label_col_indices
