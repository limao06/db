"""PostgreSQL SQL workbench routes."""

import os
import uuid

from flask import Blueprint, jsonify, request

from core.config import UPLOAD_DIR
from services.postgres_service import execute_postgres_sql, is_readonly_sql

bp = Blueprint("postgres_api", __name__)


@bp.route("/api/postgres/test", methods=["POST"])
def postgres_test_connection():
    data = request.json or {}
    try:
        result = execute_postgres_sql(data.get("connection", {}), "select current_database() as database, current_user as user, now() as server_time", 1)
        return jsonify({"ok": True, "result": result})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@bp.route("/api/postgres/query", methods=["POST"])
def postgres_query():
    data = request.json or {}
    sql = data.get("sql", "")
    allow_write = bool(data.get("allow_write", False))
    max_rows = int(data.get("max_rows", 500) or 500)
    max_rows = max(1, min(max_rows, 5000))

    if not allow_write and not is_readonly_sql(sql):
        return jsonify({"error": "默认只允许 SELECT/WITH/SHOW/EXPLAIN。若确认需要执行写入类 SQL，请勾选“允许非查询 SQL”。"}), 400

    try:
        result = execute_postgres_sql(data.get("connection", {}), sql, max_rows)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@bp.route("/api/postgres/analyze", methods=["POST"])
def postgres_query_to_analysis():
    data = request.json or {}
    sql = data.get("sql", "")
    max_rows = int(data.get("max_rows", 5000) or 5000)
    max_rows = max(1, min(max_rows, 20000))

    if not is_readonly_sql(sql):
        return jsonify({"error": "发送到 BI 分析只支持查询类 SQL。"}), 400

    try:
        import pandas as pd
        result = execute_postgres_sql(data.get("connection", {}), sql, max_rows)
        if not result.get("has_result") or not result.get("rows"):
            return jsonify({"error": "SQL 没有返回可分析的数据。"}), 400
        df = pd.DataFrame(result["rows"], columns=result["columns"])
        output_name = f"postgres_{uuid.uuid4().hex[:8]}.xlsx"
        output_path = os.path.join(UPLOAD_DIR, output_name)
        df.to_excel(output_path, index=False)
        return jsonify({
            "saved_filename": output_name,
            "columns": result["columns"],
            "total_rows": len(df),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400
