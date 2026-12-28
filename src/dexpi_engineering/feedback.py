"""Explicit one-hot physical state feedback mappings; no controller access."""
from collections import Counter

from .project import text
from .eventlog import traced


def validate_feedback(project, matrix):
    mappings = matrix.get("feedback_mappings", [])
    if not isinstance(mappings, list):
        raise ValueError("Feedback mappings must be a list")
    command_tags = {a.get("command_tag") for s in matrix["sequences"] for st in s["steps"] for a in st["activations"]}
    command_tags.update(s.get("step_tag") for s in matrix["sequences"])
    used_objects, used_tags = set(), set()
    for m in mappings:
        k = (m["sheet"], m["item"])
        if k in used_objects:
            raise ValueError("Duplicate feedback mapping for object")
        used_objects.add(k)
        try:
            states = project["sheets"][k[0]]["context"]["port_state_model"]["items"][k[1]]["standen"]
        except KeyError as exc:
            raise ValueError("Unknown feedback object or state definition") from exc
        allowed = set(states) - {"always", "altijd"}
        tags = m.get("states")
        if not allowed or not isinstance(tags, dict) or set(tags) != allowed:
            raise ValueError("Map exactly one feedback tag for every selectable state")
        for tag in tags.values():
            text(tag, "feedback tag")
            if tag in used_tags or tag in command_tags:
                raise ValueError("Feedback tags must be distinct from other feedback, command and step tags")
            used_tags.add(tag)


def decode_feedback(matrix, tags):
    """No interpolation, command fallback or false-is-closed assumptions."""
    states, rows = {}, []
    for m in matrix.get("feedback_mappings", []):
        k = (m["sheet"], m["item"])
        values = {s: tags.get(t) for s, t in m["states"].items()}
        active = [s for s, v in values.items() if v is True]
        if any(v is None for v in values.values()):
            status = "missing_feedback"
        elif any(type(v) is not bool for v in values.values()):
            status = "invalid_feedback_type"
        elif len(active) > 1:
            status = "conflicting_feedback"
        elif not active:
            status = "no_confirmed_state"
        else:
            status = "confirmed"
            states[k] = {"active": False, "state": active[0], "conditional": False}
        rows.append({"sheet": k[0], "item": k[1], "status": status, "observed_state": active[0] if status == "confirmed" else None})
    return states, rows


@traced("feedback_comparison")
def compare_feedback(project, matrix, snapshot):
    from .observations import compare_snapshot
    from .activation import selections
    report = compare_snapshot(project, matrix, snapshot)
    expected, _ = selections(project, matrix, report["selected_steps"])
    observed, rows = decode_feedback(matrix, snapshot["tags"])
    for row in rows:
        k = (row["sheet"], row["item"])
        e = expected.get(k)
        row["expected_state"] = e.get("state") if e else None
        if row["status"] == "confirmed":
            row["status"] = ("unassigned_expectation" if not e or e["conditional"] or e.get("state") is None
                             else "match" if observed[k]["state"] == e["state"] else "mismatch")
    mapped={(r["sheet"], r["item"]) for r in rows}
    for k, e in expected.items():
        if e.get("state") is not None and k not in mapped:
            rows.append({"sheet": k[0], "item": k[1], "status": "missing_feedback_mapping",
                         "observed_state": None, "expected_state": e["state"]})
    return {**report, "feedback": rows, "feedback_counts": dict(Counter(r["status"] for r in rows)),
            "limitations": "Offline command and one-hot feedback comparison. Signals are not independent proof of equipment position, flow or safety."}
