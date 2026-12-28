"""Offline timestamped tag samples and expected/feedback route replay."""
import csv
import io
from datetime import datetime, timezone
from collections import Counter
from .activation import validate_matrix
from .feedback import compare_feedback, decode_feedback
from .routes import find_route, edge_ref
from .route_checks import ref_key
from .eventlog import traced

FORMAT = "dexpi-tag-history"
MAX_FRAMES = 500
MAX_BYTES = 2 * 1024 * 1024


def tag_types(matrix):
    types = {}
    def put(tag, kind):
        if tag is not None:
            if tag in types and types[tag] != kind:
                raise ValueError("A tag cannot be mapped as both a step number and a Boolean")
            if tag == "timestamp":
                raise ValueError("The tag name timestamp is reserved in history CSV")
            types[tag] = kind
    for s in matrix["sequences"]:
        put(s.get("step_tag"), int)
        for st in s["steps"]:
            for a in st["activations"]:
                put(a.get("command_tag"), bool)
    for m in matrix.get("feedback_mappings", []):
        for tag in m["states"].values():
            put(tag, bool)
    return types


def timestamp(value):
    if not isinstance(value, str) or len(value) > 64 or "T" not in value:
        raise ValueError("Expected an ISO 8601 timestamp with timezone")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise ValueError
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Expected an ISO 8601 timestamp with timezone") from exc


@traced("history_csv_import")
def parse_csv(matrix, data):
    if not isinstance(data, str) or len(data.encode("utf-8")) > MAX_BYTES:
        raise ValueError("History CSV exceeds 2 MiB limit")
    types = tag_types(matrix)
    reader = csv.reader(io.StringIO(data.removeprefix("\ufeff"), newline=""), strict=True)
    head = next(reader, [])
    if not head or head[0] != "timestamp" or len(set(head)) != len(head) or not set(head[1:]) <= set(types):
        raise ValueError("CSV requires timestamp first and unique configured tag columns")
    frames = []
    for row in reader:
        if not row:
            continue
        if len(row) != len(head) or len(frames) >= MAX_FRAMES:
            raise ValueError("Invalid CSV column count or more than 500 samples")
        tags = {}
        for tag, raw in zip(head[1:], row[1:]):
            value = raw.strip()
            if not value:
                continue  # Unknown, no carry-forward.
            if types[tag] is bool:
                if value.lower() not in ("true", "false", "0", "1"):
                    raise ValueError("Boolean CSV tags require true/false or 0/1")
                tags[tag] = value.lower() in ("true", "1")
            else:
                if len(value) > 16 or not value.lstrip("-").isascii() or not value.lstrip("-").isdigit() or value.count("-") > 1:
                    raise ValueError("Step CSV tags require an integer")
                tags[tag] = int(value)
        frames.append({"timestamp": row[0], "tags": tags})
    history = {"format": FORMAT, "schema_version": 1, "frames": frames}
    validate_history(history)
    return history


def validate_history(history):
    frames = history.get("frames")
    if history.get("format") != FORMAT or history.get("schema_version") != 1 or not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
        raise ValueError("Expected a version 1 history with 1–500 samples")
    previous = None
    for frame in frames:
        dt = timestamp(frame["timestamp"])
        if previous is not None and dt <= previous:
            raise ValueError("History timestamps must be strictly increasing")
        previous = dt
        tags = frame.get("tags")
        if not isinstance(tags, dict) or any(not isinstance(k, str) or not k.strip() or type(v) not in (int, bool, type(None)) for k, v in tags.items()):
            raise ValueError("History tags must contain only Boolean, integer or null samples")
    return frames


def _coverage(route):
    return {ref_key(edge_ref(e)) for e in route["route_edges"]}


def _uncertain(route):
    return bool(route["warnings"])


@traced("history_replay")
def run_replay(project, matrix, history, start, end, medium):
    validate_matrix(project, matrix)
    frames = validate_history(history)
    from .project import validate
    from .isolation import TOPOLOGY_UNCERTAINTY
    topology = [f for f in validate(project)["findings"] if f["code"] in TOPOLOGY_UNCERTAINTY]
    output = []
    # Bound output growth as well as input size; never silently truncate a frame.
    import json
    report_bytes = 0
    for frame in frames:
        snap = {"format": "dexpi-tag-snapshot", "schema_version": 1, "tags": frame["tags"]}
        comparison = compare_feedback(project, matrix, snap)
        observed, _ = decode_feedback(matrix, frame["tags"])
        expected_route = find_route(project, start, end, medium, matrix, comparison["selected_steps"], max_routes=1)
        feedback_route = find_route(project, start, end, medium, observed_states=observed, max_routes=1)
        unsure = bool(topology) or bool(comparison["findings"]) or _uncertain(expected_route) or _uncertain(feedback_route)
        different = (expected_route["found"] != feedback_route["found"] or
                     _coverage(expected_route) != _coverage(feedback_route) or
                     expected_route["route_internal_groups"] != feedback_route["route_internal_groups"])
        # If either graph may be incomplete, don't assert a mismatch or match
        # of *complete* routes. The separate feedback comparison remains visible.
        outcome = "indeterminate" if unsure else "mismatch" if different else "match"
        row = {"timestamp": timestamp(frame["timestamp"]).isoformat(), "selected_steps": comparison["selected_steps"],
               "route_status": outcome, "command_counts": comparison["counts"], "feedback_counts": comparison["feedback_counts"],
               "findings": comparison["findings"]+topology, "feedback": comparison["feedback"], "assignments": comparison["assignments"],
               "expected_route": expected_route, "feedback_route": feedback_route}
        report_bytes += len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        if report_bytes > 16 * 1024 * 1024:
            raise ValueError("Replay report exceeds 16 MiB; use a shorter time window")
        output.append(row)
    return {"status": "draft", "samples": len(output), "counts": dict(Counter(f["route_status"] for f in output)),
            "command_counts": dict(sum((Counter(f["command_counts"]) for f in output), Counter())),
            "feedback_counts": dict(sum((Counter(f["feedback_counts"]) for f in output), Counter())),
            "frames": output, "limitations": "Independent sampled states, no interpolation or carry-forward. Feedback-indicated connectivity is not measured flow or verified safety."}
