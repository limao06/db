"""Extract embedded XLSX images for analysis display."""

from __future__ import annotations

import os
import posixpath
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from core.config import ANALYSIS_MEDIA_DIR
from services.analysis_media_retention import cache_key_for_dataset

PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XDR_NS = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def extract_embedded_images_by_row(xlsx_path: str, dataset_id: str, sheet_index: int = 1) -> dict[int, str]:
    """Return a mapping of zero-based DataFrame row index to static image URL."""
    if not xlsx_path or not zipfile.is_zipfile(xlsx_path):
        return {}

    safe_dataset = cache_key_for_dataset(dataset_id or Path(xlsx_path).stem)
    output_dir = Path(ANALYSIS_MEDIA_DIR) / safe_dataset
    if output_dir.exists():
        shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(xlsx_path, "r") as zf:
            drawing_target = _sheet_drawing_target(zf, sheet_index)
            if not drawing_target:
                return {}
            drawing_xml = _normalize_part_path("xl/worksheets", drawing_target)
            drawing_rels = _drawing_relationships(zf, drawing_xml)
            if drawing_xml not in zf.namelist() or not drawing_rels:
                return {}

            anchors = _drawing_image_anchors(zf.read(drawing_xml))
            row_to_url: dict[int, str] = {}
            written = 0
            for anchor in anchors:
                media_part = drawing_rels.get(anchor["embed_id"])
                if not media_part or media_part not in zf.namelist():
                    continue
                excel_row = int(anchor["row"]) + 1
                df_row = excel_row - 2
                if df_row < 0 or df_row in row_to_url:
                    continue
                ext = Path(media_part).suffix.lower() or ".png"
                filename = f"row_{df_row + 1}_{written + 1}{ext}"
                output_path = output_dir / filename
                output_path.write_bytes(zf.read(media_part))
                row_to_url[df_row] = f"/analysis-media/{safe_dataset}/{filename}"
                written += 1
            return row_to_url
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        return {}


def _sheet_drawing_target(zf: zipfile.ZipFile, sheet_index: int) -> str:
    rels_name = f"xl/worksheets/_rels/sheet{sheet_index}.xml.rels"
    if rels_name not in zf.namelist():
        return ""
    root = ET.fromstring(zf.read(rels_name))
    for rel in root.findall(f"{{{PKG_REL_NS}}}Relationship"):
        rel_type = rel.attrib.get("Type", "")
        if rel_type.endswith("/drawing"):
            return rel.attrib.get("Target", "")
    return ""


def _drawing_relationships(zf: zipfile.ZipFile, drawing_xml: str) -> dict[str, str]:
    folder = posixpath.dirname(drawing_xml)
    rels_name = f"{folder}/_rels/{posixpath.basename(drawing_xml)}.rels"
    if rels_name not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read(rels_name))
    rels = {}
    for rel in root.findall(f"{{{PKG_REL_NS}}}Relationship"):
        rel_id = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        rel_type = rel.attrib.get("Type", "")
        if rel_id and target and rel_type.endswith("/image"):
            rels[rel_id] = _normalize_part_path(folder, target)
    return rels


def _drawing_image_anchors(xml_bytes: bytes) -> list[dict[str, str | int]]:
    root = ET.fromstring(xml_bytes)
    anchors = []
    for anchor in list(root):
        from_marker = anchor.find(f"{{{XDR_NS}}}from")
        if from_marker is None:
            continue
        row_el = from_marker.find(f"{{{XDR_NS}}}row")
        if row_el is None:
            continue
        blip = anchor.find(f".//{{{A_NS}}}blip")
        if blip is None:
            continue
        embed_id = blip.attrib.get(f"{{{REL_NS}}}embed", "")
        if not embed_id:
            continue
        try:
            row = int(row_el.text or "0")
        except ValueError:
            continue
        anchors.append({"row": row, "embed_id": embed_id})
    return sorted(anchors, key=lambda item: int(item["row"]))


def _normalize_part_path(base_folder: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(base_folder, target))
