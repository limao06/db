"""Page rendering routes."""

from flask import Blueprint, render_template, send_from_directory

from core.config import ANALYSIS_MEDIA_DIR

bp = Blueprint("pages", __name__)


@bp.route("/")
def index():
    return render_template("index.html")

@bp.route("/analysis")
def analysis_dashboard():
    """渲染独立的数据分析中心页面。"""
    return render_template("analysis.html")

@bp.route("/postgres")
def postgres_dashboard():
    """渲染 PostgreSQL 数据接入与 SQL 工作台页面。"""
    return render_template("postgres.html")


@bp.route("/analysis-media/<path:filename>")
def analysis_media(filename):
    """Serve persisted spreadsheet images extracted for the analysis page."""
    return send_from_directory(ANALYSIS_MEDIA_DIR, filename)
