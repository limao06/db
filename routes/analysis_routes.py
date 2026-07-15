"""Amazon commercial analysis and Excel export routes."""

from flask import Blueprint

from services.analysis_service import (
    analyze_data_response,
    export_excel_report_response,
    export_html_report_response,
)

bp = Blueprint("analysis_api", __name__)


@bp.route("/api/analyze", methods=["POST"])
def analyze_data():
    return analyze_data_response()


@bp.route("/api/export/excel", methods=["POST"])
def export_excel_report():
    return export_excel_report_response()


@bp.route("/api/export/html", methods=["POST"])
def export_html_report():
    return export_html_report_response()
