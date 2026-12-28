"""Reviewed forbidden connections between explicit process endpoints.

A connected path is a potential segregation conflict, not evidence of actual
contamination. Different service labels are allowed to meet only through
explicit modeled internal chambers, never through an ambiguous junction.
"""
from collections import Counter
import networkx as nx
from .project import sheet_index, node, text, validate
from .routes import _graph, _edge_rows, _corridor, _physical_rows, _path_rows
from .eventlog import emit, traced

TOPOLOGY_UNCERTAINTY = {"open_endpoint", "unknown_physical_port", "port_medium_mismatch",
                        "mixed_medium_junction", "shared_named_port", "unusable_offpage_connector",
                        "unlinked_offpage_connector"}


def validate_isolation(project, matrix):
    rules = matrix.get("isolation_checks", [])
    if not isinstance(rules, list):
        raise ValueError("Isolation checks must be a list")
    index = sheet_index(project)
    seqs = {s["id"]: {st["number"] for st in s["steps"]} for s in matrix["sequences"]}
    ids = set()
    for rule in rules:
        rid = text(rule["id"], "isolation rule ID")
        text(rule["name"], "isolation rule name")
        if rid in ids:
            raise ValueError("Duplicate isolation rule ID")
        ids.add(rid)
        a, b = node(rule["start"]), node(rule["end"])
        if a == b or any(n[0] not in index or index[n[0]]["ports"].get(n) in (None, "signal") for n in (a, b)):
            raise ValueError("Isolation rule requires distinct physical ports")
        # All service labels participate; endpoint labels may describe product
        # and CIP roles even when the pipe service is identical.
        cases = rule.get("cases")
        if not isinstance(cases, list) or not cases:
            raise ValueError("Isolation rule requires at least one reviewed case")
        case_ids = set()
        for case in cases:
            cid = text(case["id"], "isolation case ID")
            if cid in case_ids:
                raise ValueError("Duplicate isolation case ID")
            case_ids.add(cid)
            selected = case.get("selected_steps")
            if not isinstance(selected, list) or not selected:
                raise ValueError("Isolation case needs at least one step")
            used = set()
            for s in selected:
                sid, st = s["sequence"], s["step"]
                if sid in used or type(st) is not int or sid not in seqs or st not in seqs[sid]:
                    raise ValueError("Invalid isolation case selection")
                used.add(sid)


def check_connection(project, start, end, states, warnings=()):
    index = sheet_index(project)
    a, b = node(start), node(end)
    media = {m for sheet in index.values() for m in sheet["ports"].values() if m != "signal"}
    adjacency, unknown = _graph(project, media, states)
    if a == b or a not in adjacency or b not in adjacency:
        raise ValueError("Isolation endpoints must be distinct physical ports")
    g, records = _edge_rows(adjacency)
    corridor = _corridor(g, a, b)
    found = a in corridor
    tokens = {t for t, (x, y, _) in records.items() if corridor.has_edge(x, t) and corridor.has_edge(t, y)}
    topology = [f for f in validate(project)["findings"] if f["code"] in TOPOLOGY_UNCERTAINTY]
    uncertainties = list(warnings) + unknown + topology
    groups = {}
    for t in tokens:
        x, y, meta = records[t]
        if meta["kind"] == "internal":
            port, group = (x, y) if len(x) == 3 else (y, x)
            groups.setdefault(group, set()).add(port[2])
    return {"found": found, "status": "fail" if found else "indeterminate" if uncertainties else "pass",
            "start": start, "end": end, "route_edges": _physical_rows(tokens, records),
            "route_internal_groups": [{"sheet": g[1], "item": g[2], "ports": sorted(ps)} for g, ps in sorted(groups.items())],
            "path": _path_rows(nx.shortest_path(corridor, a, b), records) if found else [],
            "warnings": uncertainties, "reachable_outside_route": [], "route_count": None if found else 0,
            "route_list_complete": not found, "coverage_complete": True}


@traced("isolation_checks")
def run_isolation(project, matrix):
    from .activation import validate_matrix, selections
    validate_matrix(project, matrix)
    results = []
    for rule in matrix.get("isolation_checks", []):
        for case in rule["cases"]:
            states, warnings = selections(project, matrix, case["selected_steps"])
            result = check_connection(project, rule["start"], rule["end"], states, warnings)
            results.append({**result, "rule_id": rule["id"], "name": rule["name"], "case_id": case["id"],
                            "selected_steps": case["selected_steps"]})
            emit("isolation_case_checked", "INFO" if result["status"] == "pass" else "WARNING",
                 outcome=result["status"], findings=len(result["warnings"]))
    return {"status": "draft", "cases": len(results), "counts": dict(Counter(r["status"] for r in results)),
            "results": results, "limitations": "Pass means no modeled forbidden connectivity and no detected topology/state uncertainty; not proof of isolation, cleanliness or safety."}
