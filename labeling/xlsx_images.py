"""Zip-level helpers for preserving embedded XLSX images.

openpyxl is good at cell edits, but its image writer can drop embedded media
when workbooks are large or image streams have already been read.  These
helpers save workbook cell changes first, then restore the original XLSX
drawing/media package directly and adjust anchors for row/column edits.
"""

from __future__ import annotations

import os
import posixpath
import re
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree as ET

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
XDR_NS = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

ET.register_namespace("", MAIN_NS)
ET.register_namespace("r", REL_NS)
ET.register_namespace("xdr", XDR_NS)

IMAGE_CONTENT_TYPES = {
    "bmp": "image/bmp",
    "emf": "image/x-emf",
    "gif": "image/gif",
    "jpeg": "image/jpeg",
    "jpg": "image/jpeg",
    "png": "image/png",
    "svg": "image/svg+xml",
    "tif": "image/tiff",
    "tiff": "image/tiff",
    "wmf": "image/x-wmf",
}


def has_xlsx_images(path: str) -> bool:
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path, "r") as zf:
        return any(name.startswith("xl/media/") for name in zf.namelist())


def repair_xlsx_relationship_targets(path: str) -> bool:
    """Repair obvious broken drawing/image relationship targets in-place.

    Some exported workbooks contain a typo such as
    ``../drawings/drawing1l.xml`` while the archive only contains
    ``xl/drawings/drawing1.xml``. openpyxl raises KeyError before we can label
    the file. This repair is intentionally narrow: it only rewrites missing
    drawing/vml/image relationship targets when there is a single clear archive
    candidate.
    """
    if not path or not zipfile.is_zipfile(path):
        return False

    try:
        with zipfile.ZipFile(path, "r") as zf:
            entries = {name: zf.read(name) for name in zf.namelist()}
    except Exception:
        return False

    names = set(entries)
    changed = False
    for rels_name, rels_bytes in list(entries.items()):
        if not rels_name.endswith(".rels"):
            continue
        try:
            root = ET.fromstring(rels_bytes)
        except ET.ParseError:
            continue

        rels_changed = False
        owner_part = _rels_owner_part(rels_name)
        owner_folder = posixpath.dirname(owner_part)
        for rel in root.findall(f"{{{PKG_REL_NS}}}Relationship"):
            rel_type = rel.attrib.get("Type", "")
            target = rel.attrib.get("Target", "")
            if not target:
                continue
            if not (
                rel_type.endswith("/drawing")
                or rel_type.endswith("/vmlDrawing")
                or rel_type.endswith("/image")
            ):
                continue

            resolved = _resolve_relationship_target(owner_folder, target)
            if rel.attrib.get("TargetMode", "").lower() == "external":
                if resolved not in names:
                    continue
                rel.attrib.pop("TargetMode", None)
                rels_changed = True
                continue
            if resolved in names:
                continue
            replacement = _find_relationship_replacement(resolved, rel_type, names)
            if not replacement:
                continue
            rel.attrib["Target"] = _relative_relationship_target(owner_folder, replacement)
            rels_changed = True

        if rels_changed:
            entries[rels_name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            changed = True

    if not changed:
        return False

    fd, temp_name = tempfile.mkstemp(suffix=".xlsx", dir=str(Path(path).parent))
    os.close(fd)
    try:
        _write_zip(temp_name, entries)
        os.replace(temp_name, path)
        return True
    finally:
        try:
            os.remove(temp_name)
        except OSError:
            pass


def save_workbook_preserving_images(
    wb,
    output_path: str,
    *,
    source_path: str,
    sheet_index: int = 1,
    row_deletes: Iterable[int] | None = None,
    col_deletes: Iterable[int] | None = None,
    col_inserts: Iterable[tuple[int, int]] | None = None,
) -> None:
    """Save an openpyxl workbook and restore original embedded images by zip.

    Row/column positions are Excel 1-based coordinates.  Deletions are applied
    before insertions, matching the current cleaning/label-column workflows.
    """
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    if not zipfile.is_zipfile(source_path) or not has_xlsx_images(source_path):
        wb.save(output_path)
        return

    fd, temp_name = tempfile.mkstemp(suffix=".xlsx", dir=str(output.parent))
    os.close(fd)
    try:
        wb.save(temp_name)
        restore_xlsx_images(
            source_path,
            temp_name,
            output_path,
            sheet_index=sheet_index,
            row_deletes=row_deletes or [],
            col_deletes=col_deletes or [],
            col_inserts=col_inserts or [],
        )
    finally:
        try:
            os.remove(temp_name)
        except OSError:
            pass


def restore_xlsx_images(
    source_path: str,
    edited_path: str,
    output_path: str,
    *,
    sheet_index: int = 1,
    row_deletes: Iterable[int] | None = None,
    col_deletes: Iterable[int] | None = None,
    col_inserts: Iterable[tuple[int, int]] | None = None,
) -> None:
    row_deletes = sorted({row - 1 for row in (row_deletes or []) if row > 0})
    col_deletes = sorted({col - 1 for col in (col_deletes or []) if col > 0})
    col_inserts = [(col - 1, amount) for col, amount in (col_inserts or []) if col > 0 and amount > 0]

    with zipfile.ZipFile(source_path, "r") as src, zipfile.ZipFile(edited_path, "r") as edited:
        src_names = set(src.namelist())
        edited_entries = {name: edited.read(name) for name in edited.namelist()}
        image_entries = {
            name: _transform_drawing_xml(src.read(name), row_deletes, col_deletes, col_inserts)
            if name.startswith("xl/drawings/") and name.endswith(".xml")
            else src.read(name)
            for name in src_names
            if name.startswith("xl/media/")
            or name.startswith("xl/drawings/")
            or name.startswith("xl/drawings/_rels/")
        }

        if not image_entries:
            Path(output_path).write_bytes(Path(edited_path).read_bytes())
            return

        edited_entries.update(image_entries)

        content_types = _merge_content_types(
            edited_entries.get("[Content_Types].xml"),
            src.read("[Content_Types].xml") if "[Content_Types].xml" in src_names else None,
            image_entries.keys(),
        )
        if content_types:
            edited_entries["[Content_Types].xml"] = content_types

        sheet_xml_name = f"xl/worksheets/sheet{sheet_index}.xml"
        sheet_rels_name = f"xl/worksheets/_rels/sheet{sheet_index}.xml.rels"
        drawing_rels = _read_drawing_relationships(src, sheet_rels_name)

        if drawing_rels:
            edited_entries[sheet_rels_name] = _merge_sheet_relationships(
                edited_entries.get(sheet_rels_name),
                drawing_rels,
            )
            if sheet_xml_name in edited_entries:
                edited_entries[sheet_xml_name] = _ensure_sheet_drawing_refs(
                    edited_entries[sheet_xml_name],
                    [rel["Id"] for rel in drawing_rels],
                )

    _write_zip(output_path, edited_entries)


def _write_zip(path: str, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def _rels_owner_part(rels_name: str) -> str:
    folder, filename = posixpath.split(rels_name)
    if folder.endswith("/_rels"):
        folder = folder[: -len("/_rels")]
    if filename.endswith(".rels"):
        filename = filename[: -len(".rels")]
    return posixpath.normpath(posixpath.join(folder, filename))


def _resolve_relationship_target(owner_folder: str, target: str) -> str:
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(owner_folder, target))


def _relative_relationship_target(owner_folder: str, part_name: str) -> str:
    if not owner_folder:
        return part_name
    return posixpath.relpath(part_name, owner_folder)


def _find_relationship_replacement(resolved: str, rel_type: str, names: set[str]) -> str:
    if rel_type.endswith("/image"):
        search_prefix = "xl/media/"
    elif rel_type.endswith("/drawing") or rel_type.endswith("/vmlDrawing"):
        search_prefix = "xl/drawings/"
    else:
        return ""

    basename = posixpath.basename(resolved)
    exact = search_prefix + basename
    if exact in names:
        return exact

    wanted_key = _relationship_match_key(basename)
    candidates = [
        name
        for name in names
        if name.startswith(search_prefix)
        and _relationship_match_key(posixpath.basename(name)) == wanted_key
    ]
    if len(candidates) == 1:
        return candidates[0]

    wanted_ext = Path(basename).suffix.lower()
    if wanted_ext:
        stem_digits = "".join(ch for ch in Path(basename).stem if ch.isdigit())
        if stem_digits:
            candidates = [
                name
                for name in names
                if name.startswith(search_prefix)
                and Path(name).suffix.lower() == wanted_ext
                and "".join(ch for ch in Path(name).stem if ch.isdigit()) == stem_digits
            ]
            if len(candidates) == 1:
                return candidates[0]
    return ""


def _relationship_match_key(filename: str) -> str:
    path = Path(filename)
    stem = re.sub(r"[^a-z0-9]+", "", path.stem.lower())
    return f"{stem}{path.suffix.lower()}"


def _shift_index(value: int, deleted: list[int], inserts: list[tuple[int, int]]) -> int | None:
    if value in deleted:
        return None
    shifted = value - sum(1 for idx in deleted if idx < value)
    for insert_at, amount in inserts:
        if shifted >= insert_at:
            shifted += amount
    return max(0, shifted)


def _transform_drawing_xml(
    xml_bytes: bytes,
    row_deletes: list[int],
    col_deletes: list[int],
    col_inserts: list[tuple[int, int]],
) -> bytes:
    if not row_deletes and not col_deletes and not col_inserts:
        return xml_bytes
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return xml_bytes

    removed = []
    for anchor in list(root):
        from_marker = anchor.find(f"{{{XDR_NS}}}from")
        if from_marker is None:
            continue
        if not _shift_marker(from_marker, row_deletes, col_deletes, col_inserts):
            removed.append(anchor)
            continue
        to_marker = anchor.find(f"{{{XDR_NS}}}to")
        if to_marker is not None:
            _shift_marker(to_marker, row_deletes, col_deletes, col_inserts)

    for anchor in removed:
        root.remove(anchor)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _shift_marker(
    marker,
    row_deletes: list[int],
    col_deletes: list[int],
    col_inserts: list[tuple[int, int]],
) -> bool:
    col_el = marker.find(f"{{{XDR_NS}}}col")
    row_el = marker.find(f"{{{XDR_NS}}}row")
    try:
        col = int(col_el.text or "0") if col_el is not None else 0
        row = int(row_el.text or "0") if row_el is not None else 0
    except (TypeError, ValueError):
        return True

    new_col = _shift_index(col, col_deletes, col_inserts)
    new_row = _shift_index(row, row_deletes, [])
    if new_col is None or new_row is None:
        return False
    if col_el is not None:
        col_el.text = str(new_col)
    if row_el is not None:
        row_el.text = str(new_row)
    return True


def _merge_content_types(edited_bytes: bytes | None, src_bytes: bytes | None, image_names: Iterable[str]) -> bytes | None:
    if edited_bytes is None:
        return src_bytes
    try:
        edited_root = ET.fromstring(edited_bytes)
        src_root = ET.fromstring(src_bytes) if src_bytes else None
    except ET.ParseError:
        return edited_bytes

    default_exts = {
        child.attrib.get("Extension", "").lower()
        for child in edited_root.findall(f"{{{CT_NS}}}Default")
    }
    overrides = {
        child.attrib.get("PartName", "")
        for child in edited_root.findall(f"{{{CT_NS}}}Override")
    }

    if src_root is not None:
        for child in src_root.findall(f"{{{CT_NS}}}Default"):
            ext = child.attrib.get("Extension", "").lower()
            if ext and ext not in default_exts and (ext in IMAGE_CONTENT_TYPES or ext in {"xml", "rels"}):
                edited_root.append(deepcopy(child))
                default_exts.add(ext)
        for child in src_root.findall(f"{{{CT_NS}}}Override"):
            part = child.attrib.get("PartName", "")
            if part.startswith("/xl/drawings/") and part not in overrides:
                edited_root.append(deepcopy(child))
                overrides.add(part)

    for name in image_names:
        if name.startswith("xl/media/"):
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext and ext not in default_exts:
                ET.SubElement(
                    edited_root,
                    f"{{{CT_NS}}}Default",
                    {"Extension": ext, "ContentType": IMAGE_CONTENT_TYPES.get(ext, f"image/{ext}")},
                )
                default_exts.add(ext)

    return ET.tostring(edited_root, encoding="utf-8", xml_declaration=True)


def _read_drawing_relationships(zf: zipfile.ZipFile, rels_name: str) -> list[dict[str, str]]:
    if rels_name not in zf.namelist():
        return []
    try:
        root = ET.fromstring(zf.read(rels_name))
    except ET.ParseError:
        return []
    rels = []
    for rel in root.findall(f"{{{PKG_REL_NS}}}Relationship"):
        rel_type = rel.attrib.get("Type", "")
        if rel_type.endswith("/drawing") or rel_type.endswith("/vmlDrawing"):
            rels.append(dict(rel.attrib))
    return rels


def _merge_sheet_relationships(edited_bytes: bytes | None, drawing_rels: list[dict[str, str]]) -> bytes:
    if edited_bytes:
        try:
            root = ET.fromstring(edited_bytes)
        except ET.ParseError:
            root = ET.Element(f"{{{PKG_REL_NS}}}Relationships")
    else:
        root = ET.Element(f"{{{PKG_REL_NS}}}Relationships")

    by_id = {
        child.attrib.get("Id"): child
        for child in root.findall(f"{{{PKG_REL_NS}}}Relationship")
        if child.attrib.get("Id")
    }
    for rel in drawing_rels:
        rel_id = rel.get("Id")
        if not rel_id:
            continue
        if rel_id in by_id:
            by_id[rel_id].attrib.update(rel)
        else:
            ET.SubElement(root, f"{{{PKG_REL_NS}}}Relationship", rel)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _ensure_sheet_drawing_refs(sheet_xml: bytes, drawing_rel_ids: list[str]) -> bytes:
    try:
        root = ET.fromstring(sheet_xml)
    except ET.ParseError:
        return sheet_xml

    existing = {
        node.attrib.get(f"{{{REL_NS}}}id")
        for node in root.findall(f"{{{MAIN_NS}}}drawing")
    }
    for rel_id in drawing_rel_ids:
        if rel_id and rel_id not in existing:
            drawing = ET.Element(f"{{{MAIN_NS}}}drawing", {f"{{{REL_NS}}}id": rel_id})
            root.append(drawing)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
