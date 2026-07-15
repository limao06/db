"""Labeling execution loop and single-row model calls."""

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional

import openpyxl
import pandas as pd
from openai import OpenAI

from .excel import ensure_label_columns, extract_cell_image, populate_picture_column_from_urls
from .parser import parse_label_result
from .prompt import build_user_content, has_analyzable_input
from .xlsx_images import repair_xlsx_relationship_targets, save_workbook_preserving_images

_print_lock = threading.Lock()

EMPTY_LABEL_RETRY_MARKERS = (
    "请按照指定格式输出",
    "不要输出解释、分析过程、编号或 markdown",
    "输出字段必须与表头完全一致",
)

class LabelingRunError(RuntimeError):
    """打标任务没有产出有效标签时抛出，让 Web 任务显示失败而不是假完成。"""

    def __init__(self, message: str, stats: Optional[dict] = None):
        super().__init__(message)
        self.stats = stats or {}

def _safe_print(msg: str) -> None:
    with _print_lock:
        try:
            print(msg, flush=True)
        except UnicodeEncodeError:
            import sys
            enc = getattr(sys.stdout, 'encoding', 'utf-8') or 'utf-8'
            try:
                safe_msg = msg.encode(enc, errors='replace').decode(enc)
                print(safe_msg, flush=True)
            except Exception:
                pass
        except Exception:
            # 捕获后台无控制台环境(如 pythonw 启动)时产生的 stdout 缺失异常，防止打标任务意外中断
            pass

def label_one(
    client: OpenAI,
    model: str,
    system_prompt: str,
    label_cols: list,
    idx: int,
    row_data: dict,
    column_mapping: dict,
    image_b64_list: Optional[list] = None,
    max_retries: int = 3,
) -> dict:
    """对单条数据打标，返回结果字典。"""
    base_user_content = build_user_content(row_data, column_mapping, image_b64_list)
    output_contract = (
        "请只输出一行标签结果，格式必须是表格：\n"
        + "\t".join(label_cols)
        + "\n"
        + "\t".join(["XXX"] * len(label_cols))
    )
    parsed = {k: "" for k in label_cols}
    last_error = ""

    for attempt in range(1, max_retries + 1):
        user_content = list(base_user_content)
        if attempt > 1:
            user_content.append({
                "type": "text",
                "text": "\n".join(EMPTY_LABEL_RETRY_MARKERS) + "\n" + output_contract,
            })
        else:
            user_content.append({"type": "text", "text": output_contract})

        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                temperature=0.1,
                max_tokens=1024,
                timeout=120,
            )
            text = response.choices[0].message.content or ""
            parsed = parse_label_result(text, label_cols)
            if any(parsed.values()):
                break
            last_error = "empty parsed labels"
            _safe_print(f"[Row {idx}] empty label result, retry {attempt}/{max_retries}")
        except Exception as e:
            last_error = str(e)
            _safe_print(f"[Row {idx}] API error, retry {attempt}/{max_retries}: {e}")

    if not any(parsed.values()) and last_error:
        _safe_print(f"[Row {idx}] failed after retries: {last_error}")
        parsed["_error"] = last_error
    parsed["_idx"] = idx
    _safe_print(f"[Row {idx}] done")
    return parsed

def run_labeling(
    input_file: str,
    output_file: str,
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    label_cols: list,
    column_mapping: dict,
    enable_vision: bool = False,
    image_columns: Optional[list] = None,
    workers: int = 3,
    progress_callback: Optional[Callable] = None,
) -> pd.DataFrame:
    """
    读取 Excel → 多线程打标 → 写出 Excel。

    Parameters
    ----------
    input_file        : 输入 Excel 路径
    output_file       : 输出 Excel 路径
    api_key           : API Key
    base_url          : 模型提供商 base URL
    model             : 模型名称
    system_prompt     : 系统提示词
    label_cols        : 输出标签列名列表，如 ["主题", "功能", "材质"]
    column_mapping    : {角色名: 列名} 映射
    enable_vision     : 是否开启图片识别
    image_columns     : 图片列名列表
    workers           : 并发线程数
    progress_callback : 进度回调 callback(done, total)
    """
    if str(input_file).lower().endswith(".xlsx"):
        repair_xlsx_relationship_targets(input_file)

    df = pd.read_excel(input_file, dtype=str).fillna("")
    total = len(df)
    if progress_callback:
        progress_callback(0, total)

    # DataFrame 只用于任务调度和返回；最终写文件使用 openpyxl 保留原工作簿格式和图片。
    for col in label_cols:
        if col not in df.columns:
            df[col] = ""

    wb = openpyxl.load_workbook(input_file)
    ws = wb.active

    total_worksheet_images = len(ws._images) if getattr(ws, "_images", None) else 0
    if total_worksheet_images > 0:
        _safe_print(f"📷 工作簿中共有 {total_worksheet_images} 张嵌入图片")
    elif enable_vision and image_columns:
        _safe_print("⚠️ 已开启图片识别但工作簿中没有检测到嵌入图片，请确认图片列是否正确")

    image_ops = {"col_deletes": [], "col_inserts": []}
    label_col_indices = ensure_label_columns(ws, label_cols, image_ops=image_ops)
    picture_fill_stats = {"filled": 0, "embedded": 0, "formula": 0}
    if total_worksheet_images <= 0:
        picture_fill_stats = populate_picture_column_from_urls(ws)
    if picture_fill_stats.get("filled"):
        _safe_print(f"🖼️ 已根据图片 URL 写入图片显示公式 {picture_fill_stats['filled']} 条")

    col_name_to_idx = {}
    # 建立列名到索引的映射，供图片提取使用。
    for cell in ws[1]:
        if cell.value is not None:
            col_name_to_idx[str(cell.value)] = cell.column - 1  # 0-indexed

    client = OpenAI(api_key=api_key, base_url=base_url)

    done_count = 0
    skipped_count = 0
    success_count = 0
    failed_count = 0
    failure_samples = []
    processed_indices = set()
    preflight_failed = False
    futures = {}

    def get_row_images(row_idx: int) -> Optional[list]:
        if not (enable_vision and ws and image_columns):
            return None
        row_images = []
        for img_col_name in image_columns:
            col_idx = col_name_to_idx.get(img_col_name)
            if col_idx is not None:
                b64 = extract_cell_image(ws, row_idx, col_idx)
                if b64:
                    row_images.append(b64)
        return row_images or None

    def write_result_to_outputs(row_idx: int, res: dict) -> bool:
        has_value = any(res.get(col, "") for col in label_cols)
        for col in label_cols:
            value = res.get(col, "")
            df.at[row_idx, col] = value
            excel_col = label_col_indices.get(col)
            if excel_col:
                ws.cell(row=row_idx + 2, column=excel_col, value=value)
        return has_value

    try:
        # 批量并发前先预检一条有效数据，避免 API Key/账号/模型配置错误时 400+ 行快速空跑。
        for idx, row in df.iterrows():
            row_data = row.to_dict()
            images = get_row_images(idx)
            if not has_analyzable_input(row_data, column_mapping, images):
                continue

            _safe_print(f"[Row {idx}] preflight check")
            res = label_one(
                client,
                model,
                system_prompt,
                label_cols,
                idx,
                row_data,
                column_mapping,
                images,
            )
            processed_indices.add(idx)
            done_count += 1
            if write_result_to_outputs(idx, res):
                success_count += 1
            else:
                failed_count += 1
                preflight_failed = True
                err_msg = res.get("_error") or "预检未得到有效标签"
                failure_samples.append(f"第 {idx + 2} 行预检失败：{err_msg}")
            if progress_callback:
                progress_callback(done_count, total)
            break

        with ThreadPoolExecutor(max_workers=workers) as executor:
            for idx, row in df.iterrows():
                if preflight_failed:
                    break
                if idx in processed_indices:
                    continue
                row_data = row.to_dict()

                # 提取图片
                images = get_row_images(idx)

                if not has_analyzable_input(row_data, column_mapping, images):
                    _safe_print(f"[Row {idx}] skipped: selected input columns are empty")
                    done_count += 1
                    skipped_count += 1
                    if len(failure_samples) < 5:
                        failure_samples.append(f"第 {idx + 2} 行：所选输入列为空")
                    if progress_callback:
                        progress_callback(done_count, total)
                    continue

                future = executor.submit(
                    label_one,
                    client,
                    model,
                    system_prompt,
                    label_cols,
                    idx,
                    row_data,
                    column_mapping,
                    images,
                )
                futures[future] = idx

            for future in as_completed(futures):
                idx = futures[future]
                try:
                    res = future.result()
                    idx = res["_idx"]
                    if write_result_to_outputs(idx, res):
                        success_count += 1
                    else:
                        failed_count += 1
                        err_msg = res.get("_error") or "模型返回为空或无法解析"
                        if len(failure_samples) < 5:
                            failure_samples.append(f"第 {idx + 2} 行：{err_msg}")
                except Exception as thread_err:
                    failed_count += 1
                    if len(failure_samples) < 5:
                        failure_samples.append(f"第 {idx + 2} 行：{thread_err}")
                    _safe_print(f"[线程错误] 处理行 {idx} 时发生异常: {thread_err}")
                done_count += 1
                if progress_callback:
                    progress_callback(done_count, total)
    except Exception as e:
        _safe_print(f"打标任务异常中断: {e}")
        raise e
    finally:
        # 无论发生什么异常，都将当前打标的数据保存到 Excel 中，以便用户下载部分成功的成果
        try:
            save_workbook_preserving_images(
                wb,
                output_file,
                source_path=input_file,
                sheet_index=1,
                col_deletes=image_ops.get("col_deletes", []),
                col_inserts=image_ops.get("col_inserts", []),
            )
            final_img_count = len(ws._images) if getattr(ws, "_images", None) else 0
            url_picture_count = picture_fill_stats.get("filled", 0) if isinstance(picture_fill_stats, dict) else 0
            _safe_print(f"\n✅ 结果已写入 {output_file} (包含部分或全部成果，嵌入图片 {final_img_count} 张，URL图片公式 {url_picture_count} 条)")
        except Exception as write_err:
            _safe_print(f"写入 Excel 失败: {write_err}")
        finally:
            try:
                wb.close()
            except Exception:
                pass

    stats = {
        "total": total,
        "success": success_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "samples": failure_samples,
    }
    df.attrs["labeling_stats"] = stats

    if total == 0:
        raise LabelingRunError("输入文件没有可打标的数据行", stats)
    if success_count == 0:
        details = "；".join(failure_samples) if failure_samples else "无有效模型返回"
        raise LabelingRunError(
            f"本次打标没有任何有效标签，已停止并保留空输出供排查。请检查 API Key、模型名称、提示词和所选输入列。示例：{details}",
            stats,
        )
    if failed_count + skipped_count == total:
        details = "；".join(failure_samples) if failure_samples else "全部行失败或跳过"
        raise LabelingRunError(f"全部数据行打标失败或被跳过：{details}", stats)

    return df
