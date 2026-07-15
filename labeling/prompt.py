"""Prompt/user-content construction helpers for labeling."""

from typing import Optional

def is_empty_value(value) -> bool:
    """判断单元格值是否为空或无有效内容。"""
    if value is None:
        return True
    text = str(value).strip()
    return text == "" or text.lower() in {"nan", "none", "null"}

def has_analyzable_input(
    row_data: dict,
    column_mapping: dict,
    image_b64_list: Optional[list] = None,
) -> bool:
    """判断当前行是否有可用于模型分析的文本或图片。"""
    if image_b64_list:
        return True
    for role_name, col_name in column_mapping.items():
        if role_name == "图片":
            continue
        if not is_empty_value(row_data.get(col_name, "")):
            return True
    return False

def build_user_content(
    row_data: dict,
    column_mapping: dict,
    image_b64_list: Optional[list] = None,
) -> list:
    """
    构建用户消息内容（支持多模态）。

    Parameters
    ----------
    row_data       : 当前行数据 {列名: 值}
    column_mapping : {角色名: 列名}，如 {"商品类目": "Category"}
    image_b64_list : base64 图片列表（仅在 enable_vision 时提供）

    Returns
    -------
    content parts list（OpenAI 格式）
    """
    # 构建文本部分
    text_parts = []
    for role_name, col_name in column_mapping.items():
        if role_name == "图片":
            continue
        value = row_data.get(col_name, "")
        if is_empty_value(value):
            continue
        text_parts.append(f"{role_name}：{value}")
    text = "\n".join(text_parts)

    # 纯文本模式
    if not image_b64_list:
        return [{"type": "text", "text": text}]

    # 多模态模式
    content = [{"type": "text", "text": text}]
    for b64 in image_b64_list:
        content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/png;base64,{b64}",
            },
        })
    return content
