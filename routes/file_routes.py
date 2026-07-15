"""Upload, file metadata, cleaning preview, and download routes."""

import os
import uuid

from flask import Blueprint, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from amazon_label import parse_excel_info
from core.config import BASE_DIR, OUTPUT_DIR, UPLOAD_DIR
from services.spreadsheet_service import normalize_spreadsheet_file, prepare_cleaned_file

bp = Blueprint("files_api", __name__)


@bp.route("/api/upload", methods=["POST"])
def upload_file():
    """上传 Excel 文件并解析列信息。"""
    if "file" not in request.files:
        return jsonify({
            "error": "未收到上传文件，请确认表单字段为 file，并使用 multipart/form-data 上传",
            "content_type": request.content_type or "",
        }), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "文件名为空"}), 400
    original_filename = file.filename
    ext = os.path.splitext(original_filename)[1].lower()
    if ext not in (".xlsx", ".xls", ".csv"):
        return jsonify({"error": f"暂不支持 {ext or '未知'} 文件，请上传 .xlsx / .xls / .csv"}), 400

    # 保存文件
    safe_stem = secure_filename(os.path.splitext(original_filename)[0]) or "upload"
    safe_name = f"{uuid.uuid4().hex}_{safe_stem}{ext}"
    filepath = os.path.join(UPLOAD_DIR, safe_name)
    try:
        file.save(filepath)
    except Exception as e:
        return jsonify({"error": f"保存上传文件失败: {str(e)}"}), 400
    if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
        return jsonify({"error": "上传文件为空，请重新选择文件"}), 400

    try:
        filepath, safe_name, warning = normalize_spreadsheet_file(filepath, safe_name, ext)
        info = parse_excel_info(filepath)
        info["saved_filename"] = safe_name
        info["original_filename"] = original_filename
        if warning:
            info["warning"] = warning
        return jsonify(info)
    except Exception as e:
        try:
            os.remove(filepath)
        except OSError:
            pass
        return jsonify({"error": f"解析文件失败: {str(e)}"}), 400

@bp.route("/api/file_info", methods=["POST"])
def get_file_info():
    """解析已存在的上传/输出 Excel 文件列信息，用于打标结果进入商业分析后的字段配置。"""
    data = request.json or {}
    filename = os.path.basename(data.get("saved_filename", ""))
    if not filename:
        return jsonify({"error": "未指定文件"}), 400

    for folder in (OUTPUT_DIR, UPLOAD_DIR, BASE_DIR):
        filepath = os.path.join(folder, filename)
        if os.path.exists(filepath):
            try:
                info = parse_excel_info(filepath)
                info["saved_filename"] = filename
                info["original_filename"] = filename
                return jsonify(info)
            except Exception as e:
                return jsonify({"error": f"解析文件失败: {str(e)}"}), 400

    return jsonify({"error": f"找不到文件: {filename}"}), 404

@bp.route("/api/clean_preview", methods=["POST"])
def clean_preview():
    """预览打标前数据清洗结果，不改动原文件。"""
    data = request.json or {}
    saved_filename = os.path.basename(data.get("saved_filename", ""))
    if not saved_filename:
        return jsonify({"error": "未指定文件"}), 400

    try:
        result = prepare_cleaned_file(
            saved_filename=saved_filename,
            options=data.get("processing_options") or data.get("options") or {},
            write_clean=False,
        )
        return jsonify(result["stats"])
    except Exception as e:
        return jsonify({"error": f"清洗预览失败: {str(e)}"}), 400

@bp.route("/api/download/<filename>")
def download_file(filename):
    """安全地从 outputs 目录或 uploads 目录中下载打标数据结果，支持打标失败时开放下载部分保存结果。"""
    try:
        if os.path.exists(os.path.join(OUTPUT_DIR, filename)):
            return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)
        elif os.path.exists(os.path.join(UPLOAD_DIR, filename)):
            return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)
        else:
            return jsonify({"error": f"找不到请求的数据文件: {filename}"}), 404
    except Exception as e:
        return jsonify({"error": f"下载文件发生异常: {str(e)}"}), 500
