"""Backward-compatible public entrypoint for the labeling engine.

The implementation now lives in the focused ``labeling`` package. Existing imports
such as ``from amazon_label import run_labeling`` continue to work.
"""

from core.config import PROVIDERS
from labeling import (
    LabelingRunError,
    build_user_content,
    ensure_label_columns,
    extract_cell_image,
    get_header_columns,
    has_analyzable_input,
    is_empty_value,
    is_valid_label_result,
    label_one,
    parse_excel_info,
    parse_label_result,
    parse_table_label_result,
    read_image_bytes,
    run_labeling,
    split_table_line,
    strip_reasoning_text,
)

__all__ = [
    "PROVIDERS",
    "LabelingRunError",
    "build_user_content",
    "ensure_label_columns",
    "extract_cell_image",
    "get_header_columns",
    "has_analyzable_input",
    "is_empty_value",
    "is_valid_label_result",
    "label_one",
    "parse_excel_info",
    "parse_label_result",
    "parse_table_label_result",
    "read_image_bytes",
    "run_labeling",
    "split_table_line",
    "strip_reasoning_text",
]
