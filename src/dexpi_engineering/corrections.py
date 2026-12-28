"""Revision-bound, offline connection proposals. Never approve process topology."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import tempfile

from .topology_adapter import export_topology

FORMAT = "dexpi-connection-review"
SIDES = ("from", "to")


def digest(context):
    return sha256(json.dumps(context, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def point(p):
    if (not isinstance(p, (list, tuple)) or len(p) != 2 or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in p)):
        raise ValueError("Invalid coordinate")
    return list(p)


def distance(a, b):
    return math.dist(a, b)


def is_open(end):
    return end["item"].startswith("OPEN:")


def portkey(end):
    return end["item"], end["port"]


def endkey(edge, side):
    return edge["id"] + "|" + side


def line_length(pts):
    return sum(distance(a, b) for a, b in zip(pts, pts[1:]))


def clean(pts):
    result = []
    for p in pts:
        p = point(p)
        if not result or distance(result[-1], p) > 1e-8:
            result.append(p)
    if len(result) < 2:
        raise ValueError("Correction would create a zero-length edge")
    return result


def projection(context):
    """Expose only geometries with independently supported structural orientation."""
    if context.get("schema_version") != 1 or context.get("status") != "draft":
        raise ValueError("Expected a version 1 draft process context")
    model, shell = context["model"], context["port_state_model"]
    used = Counter(portkey(e[s]) for e in model["conns"] for s in SIDES)
    ports = {}
    for item, spec in shell["items"].items():
        for p in spec["poorten"]:
            if p.get("xy") is not None:
                key = (item, p["naam"])
                if key in ports:
                    raise ValueError("Duplicate named port")
                ports[key] = {"item": item, "port": p["naam"], "medium": p["medium"],
                              "xy": point(p["xy"]), "used": used[key]}
    # Only unassigned DXF ports may inherit a medium from a reviewed pipe.
    imported = context.get("supplied_context",{}).get("dxf_import",{})
    for obj in imported.get("objects",[]):
        for spec in obj.get("ports",[]):
            p = ports.get((obj["id"],spec["name"]))
            if p and p["medium"] == "unknown" and not spec.get("medium"):
                p["infer_medium"] = True
    unresolved = {n: point(p) for n, p in model.get("unresolved", [])}
    dispositions = model.get("connection_review", {}).get("intentional", {})
    edges, opens = [], []
    for e in model["conns"]:
        pts = [point(p) for p in e.get("geom", [])]
        votes = []
        if len(pts) >= 2:
            for i, side in enumerate(SIDES):
                end = e[side]
                anchor = (unresolved.get(end["item"].rsplit(":", 1)[-1]) if is_open(end)
                          else ports.get(portkey(end), {}).get("xy"))
                if anchor is None:
                    continue
                a, b = distance(anchor, pts[i * -1]), distance(anchor, pts[(1-i)*-1])
                # Source coordinates may be rounded to integer drawing units.
                if min(a, b) <= 1.5 and abs(a-b) > 0.1:
                    votes.append(a < b)
                elif min(a,b) > 1.5:
                    votes.append(None)
        oriented = bool(votes) and None not in votes and len(set(votes)) == 1
        if oriented and not votes[0]:
            pts.reverse()
        if oriented and line_length(pts) <= 1e-8:
            oriented = False
        edges.append({"id": e["id"], "medium": e["svc"], "points": pts, "editable": oriented,
                      "from": e["from"], "to": e["to"]})
        for i, side in enumerate(SIDES):
            if is_open(e[side]):
                key = endkey(e, side)
                xy = pts[i * -1] if oriented else unresolved.get(e[side]["item"].rsplit(":", 1)[-1])
                opens.append({"id": key, "edge": e["id"], "side": side, "medium": e["svc"],
                              "xy": xy, "editable": oriented and used[portkey(e[side])] == 1,
                              "intentional": dispositions.get(key)})
    return {"format": FORMAT, "schema_version": 1, "sheet": str(model["sheet"]),
            "source_id": context["source_id"], "base_sha256": digest(context),
            "edges": edges, "ports": list(ports.values()), "opens": opens}


def apply(context, proposal):
    """Pure transformation; returns new context and audit, leaving inputs untouched."""
    view = projection(context)
    for k in ("format", "schema_version", "sheet", "source_id", "base_sha256"):
        if proposal.get(k) != view[k]:
            raise ValueError(f"Proposal does not match source revision: {k}")
    if proposal.get("status") != "proposed" or not isinstance(proposal.get("actions"), list):
        raise ValueError("Expected a proposed action list")
    result = deepcopy(context)
    model, shell = result["model"], result["port_state_model"]
    edges = {e["id"]: e for e in model["conns"]}
    if len(edges) != len(model["conns"]):
        raise ValueError("Duplicate edge ID")
    # Verify original model/shell synchronization before any modification.
    old_shell = {e["id"]: e for e in shell["verbindingen"]}
    if len(old_shell) != len(shell["verbindingen"]) or set(old_shell) != set(edges):
        raise ValueError("Model/shell connection mismatch")
    for e in edges.values():
        q = old_shell[e["id"]]
        if (e["from"], e["to"], e["svc"], e["dir"]) != (q["van"], q["naar"], q["medium"], q["richting"]):
            raise ValueError("Model/shell connection mismatch")
    opened = {o["id"]: o for o in view["opens"]}
    geometry = {e["id"]: e for e in view["edges"]}
    ports = {(p["item"], p["port"]): p for p in view["ports"]}
    reserved, used_ports, changed, split, resolved, ids = set(), set(), set(), set(), set(), set()
    audit = []
    review = model.setdefault("connection_review", {})
    intentional = review.setdefault("intentional", {})
    # Plan first: avoid order-dependent edits to the same edge geometry.
    plans = []
    exclusive = set()
    for action in proposal["actions"]:
        aid = action["id"]
        if not isinstance(aid, str) or not aid or len(aid)>100 or aid in ids:
            raise ValueError("Invalid or duplicated action ID")
        ids.add(aid)
        source = opened.get(action["source"])
        if source is None or source["id"] in reserved:
            raise ValueError("Unknown or already handled source")
        reserved.add(source["id"])
        note = action.get("note", "")
        if not isinstance(note, str) or len(note)>4000 or (action["kind"] == "intentional" and not note.strip()):
            raise ValueError("Invalid note or missing reason for an intentional open end")
        if action["kind"] == "intentional":
            plans.append((action, source, None, []))
            continue
        if action["kind"] != "connect" or not source["editable"]:
            raise ValueError("Connection has ambiguous geometry or unsupported action")
        # A middle segment may join another open end at each side.
        if source["edge"] in exclusive or source["edge"] in split:
            raise ValueError("Conflicting geometry edit")
        if action["target"]["kind"] != "open":
            if source["edge"] in changed:
                raise ValueError("Conflicting geometry edit")
            exclusive.add(source["edge"])
        changed.add(source["edge"])
        target = action["target"]
        waypoint_data = action.get("waypoints", [])
        if not isinstance(waypoint_data, list) or len(waypoint_data)>100:
            raise ValueError("Invalid waypoints")
        route = [point(p) for p in waypoint_data]
        kind = target["kind"]
        if kind == "port":
            k = (target["item"], target["port"])
            p = ports.get(k)
            inherit = (p and p.get("infer_medium") and source["medium"] not in ("unknown","signal")
                       and target.get("assign_medium") == source["medium"])
            if p is None or p["used"] or k in used_ports or (p["medium"] != source["medium"] and not inherit):
                raise ValueError("Target port is unavailable or has a different medium")
            if p["item"] == edges[source["edge"]][("to" if source["side"]=="from" else "from")]["item"]:
                raise ValueError("Self-loop is not supported")
            used_ports.add(k)
            target = p
        elif kind == "open":
            t = opened.get(target["id"])
            if (not t or t["id"] in reserved or not t["editable"] or t["medium"] != source["medium"]
                    or t["edge"] == source["edge"] or t["edge"] in exclusive or t["edge"] in split):
                raise ValueError("Target open end is unavailable or incompatible")
            reserved.add(t["id"])
            changed.add(t["edge"])
            target = t
        elif kind == "pipe":
            t = geometry.get(target["id"])
            n, f = target["segment"], target["t"]
            if (not t or not t["editable"] or t["medium"] != source["medium"] or t["medium"]=="signal"
                    or t["id"] in changed or t["id"] in split):
                raise ValueError("Target pipe is unavailable, ambiguous or incompatible")
            if type(n) is not int or not 0 <= n < len(t["points"])-1 or type(f) not in (int,float) or not 0 <= f <= 1:
                raise ValueError("Invalid branch location")
            a,b = t["points"][n:n+2]
            xy = [a[i]+f*(b[i]-a[i]) for i in range(2)]
            first, last = t["points"][:n+1]+[xy], [xy]+t["points"][n+1:]
            if min(line_length(first),line_length(last)) < 0.1:
                raise ValueError("Branch must be inside a pipe, not at its endpoint")
            split.add(t["id"])
            target = (t, first, last, xy)
        else:
            raise ValueError("Unknown target kind")
        plans.append((action, source, target, route))

    def newid(aid, suffix, junction=False):
        token = sha256((view["base_sha256"]+"\0"+aid+"\0"+suffix).encode()).hexdigest()[:20]
        name = ("J:" if junction else "") + view["sheet"] + ":review-" + token
        if name in edges or name in model["items"] or any(name == e[s]["item"] for e in edges.values() for s in SIDES):
            raise ValueError("Generated ID collision")
        return name

    def endpoint(i, p=None):
        return {"item": i, "port": p}

    def update(e, pts):
        e["geom"] = clean(pts)
        e["len"] = line_length(e["geom"])
        e["dir"] = None if e["svc"] == "signal" else "onbekend"
        e.pop("dir_bron", None)

    extended = set()

    def attach(o, end, xy, route):
        e = edges[o["edge"]]
        resolved.add(e[o["side"]]["item"].rsplit(":",1)[-1])
        e[o["side"]] = end
        pts = e["geom"] if e["id"] in extended else geometry[e["id"]]["points"]
        extended.add(e["id"])
        extension = route + [xy]
        update(e, pts+extension if o["side"]=="to" else extension[::-1]+pts)
        intentional.pop(o["id"], None)

    moved_ends = {}
    for action, source, target, route in plans:
        aid = action["id"]
        entry = {"action": deepcopy(action), "affected_edges": [], "original_edges": []}
        if action["kind"] == "intentional":
            intentional[source["id"]] = action["note"]
        else:
            entry["original_edges"].append(deepcopy(edges[source["edge"]]))
            entry["affected_edges"].append(source["edge"])
            kind = action["target"]["kind"]
            if kind == "port":
                if target.get("infer_medium") and source["medium"] != "unknown":
                    for port in shell["items"][target["item"]]["poorten"]:
                        if port["naam"] == target["port"]:
                            port["medium"] = source["medium"]
                attach(source, endpoint(target["item"], target["port"]), target["xy"], route)
            elif kind == "open":
                entry["original_edges"].append(deepcopy(edges[target["edge"]]))
                entry["affected_edges"].append(target["edge"])
                j = endpoint(newid(aid,"join",True))
                # Common junction at target; first edge includes the explicitly drawn route.
                attach(source, j, target["xy"], route)
                attach(target, j, target["xy"], [])
            else:
                t, first, last, xy = target
                old = edges[t["id"]]
                entry["original_edges"].append(deepcopy(old))
                j = endpoint(newid(aid,"branch",True))
                new = deepcopy(old)
                new["id"] = newid(aid,"split")
                if is_open(new["to"]):
                    moved_ends[endkey(old,"to")] = endkey(new,"to")
                new["from"] = j
                old["to"] = j
                update(old, first)
                update(new, last)
                model["conns"].append(new)
                edges[new["id"]] = new
                attach(source, j, xy, route)
                entry["affected_edges"].extend([old["id"], new["id"]])
        audit.append(entry)
    for previous, current in moved_ends.items():
        if previous in intentional:
            intentional[current] = intentional.pop(previous)
    # Copy existing metadata; write synchronized topology for all edges.
    shell["verbindingen"] = []
    for e in model["conns"]:
        row = deepcopy(old_shell.get(e["id"], {}))
        row.update(id=e["id"], van=e["from"], naar=e["to"], medium=e["svc"], richting=e["dir"])
        if "dn" in e:
            row["dn"] = e["dn"]
        if "line_no" in e:
            row["lijnnummer"] = e["line_no"]
        shell["verbindingen"].append(row)
    still_open = {e[s]["item"].rsplit(":",1)[-1] for e in model["conns"] for s in SIDES if is_open(e[s])}
    if "unresolved" in model:
        model["unresolved"] = [r for r in model["unresolved"] if r[0] not in resolved-still_open]
    if "stats" in model:
        stats = model["stats"]
        stats["conns"] = len(edges)
        stats["free_unresolved"] = len(model.get("unresolved", []))
        for key, value in (("richting_getekend","getekend"),("richting_afgeleid","afgeleid"),("richting_onbekend","onbekend")):
            if key in stats:
                stats[key] = sum(e["dir"]==value for e in edges.values())
    result["review_provenance"] = {"base_sha256": view["base_sha256"], "status": "draft",
                                  "supplied_context_requires_review": bool(changed or split or context.get("review_provenance", {}).get("supplied_context_requires_review")),
                                  "actions": audit,
                                  "prior_revision": context.get("review_provenance")}
    return result, audit


def validate_and_export(context, proposal, out=None):
    """Run strict XML round trips from the original and revised models; publish only on success."""
    revised, audit = apply(context, proposal)
    parent = Path(out).parent if out is not None else None
    if out is not None:
        out = Path(out)
        if out.exists():
            raise ValueError("Output directory already exists")
        parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".connection-review-", dir=parent) as tmp:
        tmp = Path(tmp)
        def export(c, dest):
            return export_topology(c["model"], c["port_state_model"], c["source_id"], dest, c.get("supplied_context"))
        before = export(context, tmp/"before")
        after = export(revised, tmp/"result")
        def findings(ledger, code):
            return {json.dumps(f, sort_keys=True) for f in ledger["findings"] if f["code"]==code}
        for code in ("unmapped_physical_endpoint", "shared_port_multiple_connections"):
            # A split can move a previously unmapped endpoint to a new edge: refuse rather than hide it.
            if findings(after, code) - findings(before, code):
                raise ValueError("Correction introduced a new "+code+" finding")
        report = {"status":"draft_validated", "base_sha256":digest(context),
                  "result_sha256":digest(revised), "actions":len(audit),
                  "before":before["summary"], "after":after["summary"],
                  "roundtrip":after["roundtrip"], "findings":after["findings"],
                  "dexpi_validation":after["dexpi_validation"],
                  "remaining_open_ends":projection(revised)["opens"],
                  "supplied_context_requires_review":revised["review_provenance"]["supplied_context_requires_review"]}
        dest = tmp/"result"
        for name, data in (("process-context.json",revised),("model.json",revised["model"]),
                           ("shell.json",revised["port_state_model"]),("corrections.json",proposal),
                           ("review-validation.json",report)):
            (dest/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
        if out is not None:
            # Reserve destination without overwriting existing files.
            out.mkdir(exist_ok=False)
            for path in dest.iterdir():
                path.rename(out/path.name)
        return report
