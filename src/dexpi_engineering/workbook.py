"""Revision-bound, normalized, formula-free XLSX interchange."""
import io
import json
from zipfile import ZipFile, BadZipFile
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter, coordinate_to_tuple
from defusedxml.ElementTree import fromstring
from .activation import empty_matrix, validate_matrix
from .eventlog import traced

MAX_BYTES = 2 * 1024 * 1024
MAX_EXPANDED = 32 * 1024 * 1024
MAX_ROWS = 50000
HEADERS = {
    "Project": ("key", "value"),
    "Sequences": ("sequence_id", "name", "step_tag"),
    "Steps": ("sequence_id", "step_number", "name"),
    "Activations": ("sequence_id", "step_number", "sheet", "item", "active", "state", "condition", "command_tag"),
    "Feedback": ("sheet", "item", "state", "feedback_tag"),
    "Review": ("part", "json_chunk"),
    "Objects": ("sheet", "item", "tag", "selectable_states"),
}


def _sheet(wb, name, rows):
    ws = wb.create_sheet(name)
    for number, row in enumerate([HEADERS[name], *rows], 1):
        if number>MAX_ROWS+1:
            raise ValueError(f"{name}: worksheet row limit exceeded")
        ws.append(row)
        for cell in ws[number]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # Never emit formulas from untrusted identifiers.
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17384E")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, header in enumerate(HEADERS[name], 1):
        ws.column_dimensions[get_column_letter(i)].width = 38 if header in ("value", "json_chunk", "selectable_states") else 24


@traced("matrix_workbook_export")
def export_workbook(project, matrix=None):
    if matrix is None:
        matrix = empty_matrix(project)
    validate_matrix(project, matrix)
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Project", [("format", "dexpi-activation-workbook"), ("schema_version", 1),
                           ("project_sha256", matrix["project_sha256"])])
    _sheet(wb, "Sequences", [(s["id"], s["name"], s.get("step_tag")) for s in matrix["sequences"]])
    _sheet(wb, "Steps", [(s["id"], st["number"], st["name"]) for s in matrix["sequences"] for st in s["steps"]])
    _sheet(wb, "Activations", [(s["id"], st["number"], a["sheet"], a["item"], a["active"], a.get("state"),
                                a.get("condition"), a.get("command_tag")) for s in matrix["sequences"] for st in s["steps"] for a in st["activations"]])
    _sheet(wb, "Feedback", [(m["sheet"], m["item"], state, tag) for m in matrix.get("feedback_mappings", []) for state, tag in m["states"].items()])
    extras = {k: v for k, v in matrix.items() if k not in ("format", "schema_version", "project_sha256", "sequences", "feedback_mappings")}
    raw = json.dumps(extras, ensure_ascii=False, allow_nan=False)
    _sheet(wb, "Review", [(i // 16000, raw[i:i+16000]) for i in range(0, len(raw), 16000)])
    _sheet(wb, "Objects", [(s, i, obj.get("tag"), ", ".join(sorted(set(c["port_state_model"]["items"][i].get("standen", {})) - {"always", "altijd"})))
                           for s, r in project["sheets"].items() for c in [r["context"]] for i, obj in c["model"]["items"].items()])
    out = io.BytesIO()
    wb.save(out)
    wb.close()
    value = out.getvalue()
    _check_archive(value)
    return value


def _check_archive(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("Workbook exceeds 2 MiB limit")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 200 or sum(m.file_size for m in members) > MAX_EXPANDED:
                raise ValueError("Workbook expanded size exceeds limit")
            if len({m.filename for m in members}) != len(members):
                raise ValueError("Duplicate workbook parts")
            for m in members:
                name = m.filename.lower()
                if "vbaproject" in name or "externallinks" in name or m.flag_bits & 1:
                    raise ValueError("Macros, external links and encrypted parts are not supported")
                if name.endswith((".xml", ".rels")):
                    root = fromstring(archive.read(m), forbid_dtd=True)
                    if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                        # Do not let a forged worksheet dimension hide data or force
                        # read-only iteration through millions of empty rows.
                        for e in root.iter():
                            tag=e.tag.rsplit("}",1)[-1]
                            if tag=="f":
                                raise ValueError("Worksheet formulas are not supported")
                            if tag=="row" and (not e.get("r") or not 1<=int(e.get("r"))<=MAX_ROWS+1):
                                raise ValueError("Worksheet row limit exceeded")
                            if tag=="c":
                                r,c=coordinate_to_tuple(e.get("r",""))
                                if not 1<=r<=MAX_ROWS+1 or not 1<=c<=max(map(len,HEADERS.values())):
                                    raise ValueError("Worksheet cell limit exceeded")
                    if name.endswith(".rels") and any(x.get("TargetMode") == "External" for x in root):
                        raise ValueError("External workbook relationships are not supported")
    except BadZipFile as exc:
        raise ValueError("Expected an XLSX workbook") from exc


def _rows(wb, name):
    ws = wb[name]
    if ws.max_row is None or ws.max_column is None or ws.max_row > MAX_ROWS+1 or ws.max_column != len(HEADERS[name]):
        raise ValueError(f"{name}: invalid worksheet dimensions")
    ws.reset_dimensions()
    for number, row in enumerate(ws.iter_rows(max_col=max(map(len,HEADERS.values()))), 1):
        if any(c.data_type in ("f", "e") for c in row):
            raise ValueError(f"{name} row {number}: formulas and cell errors are not supported")
        if any(c.value is not None for c in row[len(HEADERS[name]):]):
            raise ValueError(f"{name}: unexpected cell outside expected headers")
        values = tuple(c.value for c in row[:len(HEADERS[name])])
        if number == 1:
            if values != HEADERS[name]:
                raise ValueError(f"{name}: unexpected headers")
        elif any(v is not None for v in values):
            yield values


def _optional(row, keys, values):
    row.update({k: v for k, v in zip(keys, values) if v is not None})
    return row


@traced("matrix_workbook_import")
def import_workbook(project, data):
    _check_archive(data)
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if set(wb.sheetnames) != set(HEADERS):
            raise ValueError("Use the exported workbook template; sheet names must match")
        tables = {name: list(_rows(wb, name)) for name in HEADERS}
    finally:
        wb.close()
    matrix = empty_matrix(project)
    meta = dict(tables["Project"])
    if len(tables["Project"]) != 3 or meta != {"format": "dexpi-activation-workbook", "schema_version": 1, "project_sha256": matrix["project_sha256"]}:
        raise ValueError("Workbook does not match project revision")
    sequences, steps, feedback = {}, {}, {}
    for sid, name, tag in tables["Sequences"]:
        if sid in sequences:
            raise ValueError("Duplicate sequence row")
        sequences[sid] = _optional({"id": sid, "name": name, "steps": []}, ["step_tag"], [tag])
    for sid, number, name in tables["Steps"]:
        if sid not in sequences or type(number) is not int or (sid, number) in steps:
            raise ValueError("Unknown sequence, invalid or duplicate step row")
        step = {"number": number, "name": name, "activations": []}
        steps[sid, number] = step
        sequences[sid]["steps"].append(step)
    for sid, number, sheet, item, active, state, condition, command in tables["Activations"]:
        if type(number) is not int or (sid, number) not in steps or type(active) is not bool:
            raise ValueError("Activation requires an existing integer step and explicit Excel TRUE/FALSE")
        steps[sid, number]["activations"].append(_optional({"sheet": sheet, "item": item, "active": active},
                                                               ["state", "condition", "command_tag"], [state, condition, command]))
    for sheet, item, state, tag in tables["Feedback"]:
        m = feedback.setdefault((sheet, item), {"sheet": sheet, "item": item, "states": {}})
        if state in m["states"]:
            raise ValueError("Duplicate feedback state row")
        m["states"][state] = tag
    parts = tables["Review"]
    if not parts or any(type(i) is not int or i != n or not isinstance(chunk, str) for n, (i, chunk) in enumerate(parts)):
        raise ValueError("Review metadata parts missing or out of order")
    extras = json.loads("".join(chunk for _, chunk in parts))
    if not isinstance(extras, dict) or set(extras) & set(matrix) or "feedback_mappings" in extras:
        raise ValueError("Invalid review metadata")
    matrix.update(extras)
    matrix["sequences"] = list(sequences.values())
    if feedback:
        matrix["feedback_mappings"] = list(feedback.values())
    validate_matrix(project, matrix)
    return matrix
