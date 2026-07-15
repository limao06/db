"""Spreadsheet upload normalization and pre-labeling cleaning."""

import os
import uuid

from amazon_label import parse_excel_info
from core.config import BASE_DIR, OUTPUT_DIR, UPLOAD_DIR
from labeling.excel import shift_images_after_row_deletes
from labeling.xlsx_images import repair_xlsx_relationship_targets, save_workbook_preserving_images

def normalize_spreadsheet_file(filepath: str, saved_filename: str, ext: str):
    """将 xls/csv/不规范 xlsx 统一清洗为 openpyxl 可读的标准 xlsx。"""
    if ext == ".xlsx":
        repair_xlsx_relationship_targets(filepath)
        try:
            parse_excel_info(filepath)
            return filepath, saved_filename, ""
        except Exception:
            pass

    import pandas as pd

    if ext == ".csv":
        df = pd.read_csv(filepath, dtype=str)
    elif ext == ".xls":
        df = pd.read_excel(filepath, dtype=str, engine="xlrd")
    elif ext == ".xlsx":
        try:
            df = pd.read_excel(filepath, dtype=str, engine="calamine")
        except ImportError as e:
            raise RuntimeError("当前环境缺少 python-calamine，无法自动修复该 Excel，请另存为标准 .xlsx 后上传") from e
    else:
        raise RuntimeError(f"不支持的文件类型: {ext}")

    clean_name = os.path.splitext(saved_filename)[0] + ".xlsx"
    clean_path = os.path.join(UPLOAD_DIR, clean_name)
    df.to_excel(clean_path, index=False)
    if clean_path != filepath:
        try:
            os.remove(filepath)
        except OSError:
            pass
    return clean_path, clean_name, "原文件格式已自动转换为标准 .xlsx，嵌入图片和复杂格式不会保留，建议用 Excel 另存为 .xlsx 后重新上传"

def find_data_file(filename: str, folders=(UPLOAD_DIR, OUTPUT_DIR, BASE_DIR)) -> str:
    safe_name = os.path.basename(filename or "")
    if not safe_name:
        return ""
    for folder in folders:
        path = os.path.join(folder, safe_name)
        if os.path.exists(path):
            return path
    return ""

def read_spreadsheet_dataframe(filepath: str):
    import pandas as pd

    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".csv":
        return pd.read_csv(filepath, dtype=str).fillna("")
    if ext == ".xls":
        return pd.read_excel(filepath, dtype=str, engine="xlrd").fillna("")
    if ext == ".xlsx":
        repair_xlsx_relationship_targets(filepath)
    try:
        return pd.read_excel(filepath, dtype=str).fillna("")
    except Exception:
        return pd.read_excel(filepath, dtype=str, engine="calamine").fillna("")

def pick_clean_column(columns, kind: str) -> str:
    normalized = [(str(col).strip(), str(col).strip().lower()) for col in columns]
    if kind == "asin":
        for col, lower in normalized:
            if lower == "asin":
                return col
        for col, lower in normalized:
            if "asin" in lower:
                return col
        return ""

    if kind == "major_bsr":
        exact_names = {"大类bsr", "大类目bsr", "大类排名", "大类目排名", "大类BSR".lower()}
        for col, lower in normalized:
            compact = lower.replace(" ", "").replace("_", "")
            if compact in exact_names:
                return col
        for col, lower in normalized:
            compact = lower.replace(" ", "").replace("_", "")
            if "bsr" in compact and any(token in compact for token in ("大类", "大类目", "major", "category")):
                return col
        for col, lower in normalized:
            compact = lower.replace(" ", "").replace("_", "")
            if compact == "bsr" or compact.endswith("bsr"):
                return col
        return ""

    return ""

def numeric_series(series):
    import pandas as pd

    cleaned = (
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("#", "", regex=False)
        .str.replace("$", "", regex=False)
        .str.replace(">", "", regex=False)
        .str.replace("<", "", regex=False)
        .str.replace("—", "", regex=False)
        .str.strip()
    )
    return pd.to_numeric(cleaned, errors="coerce")

def normalize_processing_options(raw: dict) -> dict:
    raw = raw or {}
    try:
        threshold = int(float(raw.get("bsr_threshold", 100000)))
    except Exception:
        threshold = 100000
    return {
        "dedupe_asin": bool(raw.get("dedupe_asin", True)),
        "filter_bsr": bool(raw.get("filter_bsr", True)),
        "bsr_threshold": max(0, threshold),
    }

def prepare_cleaned_file(saved_filename: str, options: dict, write_clean: bool = False) -> dict:
    import pandas as pd

    options = normalize_processing_options(options)
    filepath = find_data_file(saved_filename, folders=(UPLOAD_DIR,))
    if not filepath:
        raise FileNotFoundError("上传文件不存在，请重新上传")

    df = read_spreadsheet_dataframe(filepath)
    original_rows = int(len(df))
    asin_col = pick_clean_column(df.columns, "asin")
    bsr_col = pick_clean_column(df.columns, "major_bsr")
    warnings = []

    remove_mask = pd.Series([False] * original_rows, index=df.index)
    duplicate_removed = 0
    bsr_removed = 0

    if options["dedupe_asin"]:
        if asin_col:
            asin_values = df[asin_col].astype(str).str.strip()
            dup_mask = asin_values.ne("") & asin_values.duplicated(keep="first")
            remove_mask = remove_mask | dup_mask
            duplicate_removed = int(dup_mask.sum())
        else:
            warnings.append("未找到 ASIN 列，已跳过 ASIN 去重")

    if options["filter_bsr"]:
        if bsr_col:
            bsr_values = numeric_series(df[bsr_col])
            bsr_mask = bsr_values > options["bsr_threshold"]
            remove_mask = remove_mask | bsr_mask.fillna(False)
            bsr_removed = int(bsr_mask.fillna(False).sum())
        else:
            warnings.append("未找到大类 BSR 列，已跳过 BSR 过滤")

    removed_total = int(remove_mask.sum())
    final_rows = int(original_rows - removed_total)
    stats = {
        "original_rows": original_rows,
        "duplicate_removed": duplicate_removed,
        "bsr_removed": bsr_removed,
        "removed_total": removed_total,
        "final_rows": final_rows,
        "qualified_rows": final_rows,
        "asin_col": asin_col,
        "bsr_col": bsr_col,
        "bsr_threshold": options["bsr_threshold"],
        "dedupe_asin": options["dedupe_asin"],
        "filter_bsr": options["filter_bsr"],
        "warnings": warnings,
    }

    if not write_clean:
        return {"filepath": filepath, "saved_filename": os.path.basename(filepath), "stats": stats}

    if removed_total <= 0:
        return {"filepath": filepath, "saved_filename": os.path.basename(filepath), "stats": stats}

    clean_name = f"{uuid.uuid4().hex}_cleaned.xlsx"
    clean_path = os.path.join(UPLOAD_DIR, clean_name)
    rows_to_delete = [int(pos) + 2 for pos in range(original_rows) if bool(remove_mask.iloc[pos])]
    try:
        from openpyxl import load_workbook

        repair_xlsx_relationship_targets(filepath)
        wb = load_workbook(filepath)
        ws = wb.active
        for row_number in sorted(rows_to_delete, reverse=True):
            ws.delete_rows(row_number, 1)
        shift_images_after_row_deletes(ws, rows_to_delete)
        save_workbook_preserving_images(
            wb,
            clean_path,
            source_path=filepath,
            sheet_index=1,
            row_deletes=rows_to_delete,
        )
    except Exception:
        cleaned_df = df.loc[~remove_mask].copy()
        cleaned_df.to_excel(clean_path, index=False)
        if "普通表格" not in warnings:
            warnings.append("清洗文件已按普通表格重写，图片和复杂格式不会保留，建议减少数据量后重试")

    return {"filepath": clean_path, "saved_filename": clean_name, "stats": stats}
