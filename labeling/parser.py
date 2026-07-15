"""Model output parsing and validation helpers."""

import re

def parse_label_result(text: str, label_cols: list) -> dict:
    """从模型返回文本中解析标签结果。"""
    result = {k: "" for k in label_cols}
    if not text:
        return result

    normalized_text = strip_reasoning_text(text.strip(), label_cols)
    table_result = parse_table_label_result(normalized_text, label_cols)
    if is_valid_label_result(table_result, label_cols):
        return table_result

    label_pattern = "|".join(re.escape(label) for label in label_cols)
    for key in label_cols:
        m = re.search(
            rf"(?:^|[\n\r]|\s)\s*[-*\d.、\s]*{re.escape(key)}[：:]\s*(.*?)(?=\s*(?:{label_pattern})[：:]|$)",
            normalized_text,
            re.S,
        )
        if m:
            result[key] = m.group(1).strip()

    if is_valid_label_result(result, label_cols):
        return result

    # 兜底：模型偶尔会只输出逗号/制表符/换行分隔的 5 个值，没有字段名。
    parts = [
        item.strip()
        for item in re.split(r"[\n\r\t,，;；|]+", normalized_text)
        if item.strip()
    ]
    if len(parts) >= len(label_cols):
        for key, value in zip(label_cols, parts):
            result[key] = value
    if not is_valid_label_result(result, label_cols):
        return {k: "" for k in label_cols}
    return result

def strip_reasoning_text(text: str, label_cols: list) -> str:
    """去掉模型输出中的思考过程，避免把 <think> 内容误解析为标签。"""
    text = re.sub(r"(?is)<think>.*?</think>", "", text).strip()
    if "<think>" not in text.lower():
        return text

    lines = text.splitlines()
    for i, line in enumerate(lines):
        parts = split_table_line(line)
        matched = sum(1 for label in label_cols if label in parts)
        if matched >= min(2, len(label_cols)):
            return "\n".join(lines[i:]).strip()

    label_pattern = "|".join(re.escape(label) for label in label_cols)
    m = re.search(rf"(?:{label_pattern})\s*[：:]", text)
    if m:
        return text[m.start():].strip()
    return re.sub(r"(?is)<think>.*", "", text).strip()

def is_valid_label_result(result: dict, label_cols: list) -> bool:
    """判断解析结果是否像真实标签，而不是模型推理/提示词碎片。"""
    values = [str(result.get(col, "") or "").strip() for col in label_cols]
    if not any(values):
        return False
    bad_markers = (
        "<think>",
        "</think>",
        "we need",
        "the user wants",
        "read the prompt",
        "assistant",
        "只输出",
        "不要解释",
        "输出表格",
        "字段",
    )
    combined = "\n".join(values).lower()
    if any(marker in combined for marker in bad_markers):
        return False
    return True

def split_table_line(line: str) -> list:
    """拆分模型返回的表格行，兼容 tab、markdown 表格、逗号和连续空格。"""
    cleaned = line.strip().strip("|").strip()
    if not cleaned:
        return []
    if re.fullmatch(r"[:：\-\s|]+", cleaned):
        return []

    if "|" in cleaned:
        parts = cleaned.split("|")
    elif "\t" in cleaned:
        parts = cleaned.split("\t")
    elif "," in cleaned or "，" in cleaned:
        parts = re.split(r"[,，]", cleaned)
    else:
        parts = re.split(r"\s{2,}", cleaned)

    return [part.strip() for part in parts if part.strip()]

def parse_table_label_result(text: str, label_cols: list) -> dict:
    """解析模型直接返回的表格格式：表头一行、标签值一行。"""
    result = {k: "" for k in label_cols}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    parsed_lines = [split_table_line(line) for line in lines]
    parsed_lines = [parts for parts in parsed_lines if parts]

    for i, headers in enumerate(parsed_lines):
        header_positions = {}
        for label in label_cols:
            for idx, header in enumerate(headers):
                if header == label:
                    header_positions[label] = idx
                    break

        if len(header_positions) != len(label_cols):
            continue

        for values in parsed_lines[i + 1:]:
            if len(values) < len(headers):
                continue
            for label, idx in header_positions.items():
                result[label] = values[idx].strip()
            return result

    return result
