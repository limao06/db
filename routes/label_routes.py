"""Labeling task routes and SSE progress streaming."""

import json
import os
import queue
import threading
import time
import uuid

from flask import Blueprint, Response, jsonify, request

from amazon_label import run_labeling
from core.config import OUTPUT_DIR, PROVIDERS, UPLOAD_DIR, load_config
from core.tasks import task_queues, task_snapshot, tasks
from services.model_service import check_model_available
from services.spreadsheet_service import prepare_cleaned_file

bp = Blueprint("label_api", __name__)


@bp.route("/api/label", methods=["POST"])
def start_labeling():
    """开始打标任务，返回 task_id。"""
    data = request.json
    cfg = load_config()

    provider = data.get("provider", "deepseek")
    model = data.get("model", "")
    prompt_name = data.get("prompt_name", "")
    custom_prompt = data.get("custom_prompt", "")
    saved_filename = data.get("saved_filename", "")
    column_mapping = data.get("column_mapping", {})
    enable_vision = data.get("enable_vision", False)
    image_columns = data.get("image_columns", [])
    workers = data.get("workers", 3)
    label_cols = data.get("label_cols", cfg.get("label_cols", []))
    processing_options = data.get("processing_options", {}) or {}
    if not label_cols:
        return jsonify({"error": "未配置输出标签列"}), 400
    if not column_mapping and not (enable_vision and image_columns):
        return jsonify({"error": "未选择可用于打标的输入列。请选择商品标题、卖点等文本列；如果只选图片列，需要开启图片识别。"}), 400
    try:
        workers = max(1, min(int(workers), 10))
    except Exception:
        workers = 3

    # 获取 API key
    api_key = cfg.get("api_keys", {}).get(provider, "")
    if not api_key:
        return jsonify({"error": f"未配置 {provider} 的 API Key"}), 400

    # 获取 base_url
    provider_info = PROVIDERS.get(provider)
    if not provider_info:
        return jsonify({"error": f"未知提供商: {provider}"}), 400
    base_url = provider_info["base_url"]

    if not model:
        model = provider_info["default_model"]

    # 获取提示词
    system_prompt = custom_prompt
    if not system_prompt and prompt_name:
        system_prompt = cfg.get("prompts", {}).get(prompt_name, "")
    if not system_prompt:
        return jsonify({"error": "未提供提示词"}), 400

    # 校验文件
    saved_filename = os.path.basename(saved_filename or "")
    input_path = os.path.join(UPLOAD_DIR, saved_filename)
    if not os.path.exists(input_path):
        return jsonify({"error": "上传文件不存在，请重新上传"}), 400

    try:
        check_model_available(api_key=api_key, base_url=base_url, model=model)
    except Exception as e:
        return jsonify({"error": f"大模型校验失败：{str(e)}"}), 400

    try:
        clean_result = prepare_cleaned_file(
            saved_filename=saved_filename,
            options=processing_options,
            write_clean=True,
        )
        input_path = clean_result["filepath"]
        clean_stats = clean_result["stats"]
    except Exception as e:
        return jsonify({"error": f"数据清洗失败：{str(e)}"}), 400

    # 生成输出文件
    task_id = uuid.uuid4().hex[:8]
    output_name = f"{task_id}_result.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_name)

    # 初始化任务状态
    tasks[task_id] = {
        "status": "running",
        "done": 0,
        "total": 0,
        "error": "",
        "output_file": output_name,
        "clean_stats": clean_stats,
        "started_at": time.time(),
        "updated_at": time.time(),
    }
    task_queues[task_id] = queue.Queue()

    def progress_cb(done, total):
        tasks[task_id]["done"] = done
        tasks[task_id]["total"] = total
        tasks[task_id]["updated_at"] = time.time()
        try:
            task_queues[task_id].put(task_snapshot(task_id))
        except Exception:
            pass

    def run_task():
        try:
            run_labeling(
                input_file=input_path,
                output_file=output_path,
                api_key=api_key,
                base_url=base_url,
                model=model,
                system_prompt=system_prompt,
                label_cols=label_cols,
                column_mapping=column_mapping,
                enable_vision=enable_vision,
                image_columns=image_columns if enable_vision else None,
                workers=workers,
                progress_callback=progress_cb,
            )
            tasks[task_id]["status"] = "done"
            tasks[task_id]["updated_at"] = time.time()
            task_queues[task_id].put(task_snapshot(task_id))
        except Exception as e:
            tasks[task_id]["status"] = "error"
            tasks[task_id]["error"] = str(e)
            tasks[task_id]["updated_at"] = time.time()
            task_queues[task_id].put(task_snapshot(task_id))

    thread = threading.Thread(target=run_task, daemon=False)
    thread.start()

    return jsonify({
        "task_id": task_id,
        "output_file": output_name,
        "clean_stats": clean_stats,
        "input_rows": clean_stats.get("final_rows", 0),
    })

@bp.route("/api/task/<task_id>")
def get_task(task_id):
    """获取任务当前状态，用于页面切换后恢复后台任务进度。"""
    snapshot = task_snapshot(task_id)
    if not snapshot:
        return jsonify({"error": "任务不存在"}), 404
    return jsonify(snapshot)

@bp.route("/api/progress/<task_id>")
def task_progress(task_id):
    """SSE 端点，推送打标进度。"""
    if task_id not in tasks:
        return jsonify({"error": "任务不存在"}), 404

    def generate():
        q = task_queues.get(task_id)
        if not q:
            return
        snapshot = task_snapshot(task_id)
        if snapshot:
            yield f"data: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
            if snapshot.get("status") in ("done", "error"):
                return
        while True:
            try:
                msg = q.get(timeout=30)
                yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                if msg.get("status") in ("done", "error"):
                    break
            except queue.Empty:
                yield f"data: {json.dumps({'heartbeat': True})}\n\n"

    return Response(generate(), mimetype="text/event-stream")
