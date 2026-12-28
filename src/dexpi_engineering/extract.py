"""DXF → draft process model. Physical candidate links are undirected."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import ezdxf
from .tank_outlines import outlines

CLASSES = {
    "Tank": "equipment", "CentrifugalPump": "equipment",
    "HeatExchanger": "equipment", "OperatedValve": "component",
    "ButterflyValve": "component", "ProcessInstrumentationFunction": "instrument",
    "FlowInPipeOffPageConnector": "connector", "FlowOutPipeOffPageConnector": "connector",
}
TAG = re.compile(r"[A-Za-z]{1,12}-?[0-9]{2,12}[A-Za-z]?[A-Za-z0-9_.-]*", re.ASCII)


def point(v):
    x, y, z = (float(v[0]), float(v[1]), float(v[2]))
    if not all(map(math.isfinite, (x, y, z))) or abs(z) > 1e-8:
        raise ValueError("Non-planar or non-finite geometry")
    return [x, y]


def load_rules(path):
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_rules(rules)


def validate_rules(rules):
    tol = rules["snap_tolerance"]
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or not math.isfinite(tol) or tol <= 0:
        raise ValueError("snap_tolerance must be finite and positive")
    gap = rules.get("crossing_gap_length", 0)
    if type(gap) not in (int,float) or not math.isfinite(gap) or gap < 0 or (gap and gap <= 2*tol):
        raise ValueError("Crossing gap must be zero or larger than twice the snap tolerance")
    layers = rules["pipe_layers"]
    if not isinstance(layers, dict) or not layers or any(not isinstance(v, str) or not v for v in layers.values()):
        raise ValueError("pipe_layers must map layer names to nonempty network groups")
    if len({k.casefold() for k in layers}) != len(layers):
        raise ValueError("Duplicate pipe layers")
    ignored = rules.get("ignore_layers", [])
    if not isinstance(ignored, list) or not all(isinstance(s, str) for s in ignored):
        raise ValueError("ignore_layers must be a list of strings")
    # An excluded layer takes precedence without losing its medium mapping.
    tags = rules.get("tag_attributes", ["TAG"])
    if not isinstance(tags, list) or not tags or not all(isinstance(s, str) for s in tags):
        raise ValueError("tag_attributes must be a nonempty string list")
    blocks = rules["blocks"]
    if not isinstance(blocks, dict) or not blocks or len({k.casefold() for k in blocks}) != len(blocks):
        raise ValueError("blocks must contain unique block names")
    for name, rule in blocks.items():
        if rule["class"] not in CLASSES:
            raise ValueError(f"{name}: unsupported class")
        ports = rule.get("ports", {})
        if not isinstance(ports, dict):
            raise ValueError(f"{name}: ports must be an object")
        for port, coords in ports.items():
            if not port or ":" in port or len(coords) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in coords):
                raise ValueError(f"{name}: invalid port {port}")
        if CLASSES[rule["class"]] == "instrument" and ports:
            raise ValueError(f"{name}: signal ports are not supported as pipe ports")
        states = rule.get("states", {})
        parts = rule.get("parts", [])
        if (states or parts) and CLASSES[rule["class"]] != "component":
            raise ValueError(f"{name}: only valves support states and parts")
        if not isinstance(states, dict) or not isinstance(parts, list):
            raise ValueError(f"{name}: invalid valve definition")
        for state, groups in states.items():
            if not state.strip() or not isinstance(groups, list):
                raise ValueError(f"{name}: invalid state")
            used = set()
            for group in groups:
                if not isinstance(group, list) or len(group) < 2:
                    raise ValueError(f"{name}: each group needs two or more ports")
                for port in group:
                    if port not in ports or port in used:
                        raise ValueError(f"{name}: unknown or repeated port in {state}")
                    used.add(port)
        for part in parts:
            if not isinstance(part, dict) or not isinstance(part.get("block"), str) or not part["block"].strip():
                raise ValueError(f"{name}: invalid part")
            offset = part.get("offset")
            if not isinstance(offset, list) or len(offset) != 2 or not all(
                    type(v) in (float, int) and math.isfinite(v) for v in offset):
                raise ValueError(f"{name}: invalid part offset")
        if type(rule.get("endpoint_ports_only",False)) is not bool:
            raise ValueError("endpoint_ports_only must be boolean")
        if rule.get("endpoint_ports_only") and (states or CLASSES[rule["class"]] not in ("equipment","component")):
            raise ValueError("Endpoint-only ports require equipment or valves without state groups")
        media = rule.get("port_media", {})
        if not isinstance(media, dict) or any(k not in ports or not isinstance(v, str) or not v.strip() for k,v in media.items()):
            raise ValueError(f"{name}: invalid port_media")
        if CLASSES[rule["class"]] == "connector":
            if len(ports) != 1 or not isinstance(rule.get("code_attribute"), str) or not rule["code_attribute"].strip():
                raise ValueError(f"{name}: off-page connector requires one port and code_attribute")
            if "drawing_attribute" in rule and not isinstance(rule["drawing_attribute"], str):
                raise ValueError(f"{name}: invalid drawing_attribute")
    from .text_tags import validate
    validate(rules.get("text_tag_rules",[]),blocks)
    return rules


def inventory(path):
    doc = ezdxf.readfile(path)
    audit = doc.audit()
    entities = list(doc.modelspace())
    return {
        "source": Path(path).name, "insunits": doc.units,
        "entity_types": dict(Counter(e.dxftype() for e in entities)),
        "layers": dict(sorted(Counter(e.dxf.layer for e in entities).items())),
        "blocks": [
            {"name": name, "count": len(group),
             "attributes": sorted({a.dxf.tag for e in group for a in e.attribs})}
            for name, group in sorted(_groups(entities).items())
        ],
        "paper_layouts": [{"name": layout.name, "entities": len(layout)} for layout in doc.layouts if not layout.is_modelspace],
        "audit_errors": len(audit.errors), "audit_fixes": len(audit.fixes),
    }


def _groups(entities):
    groups = defaultdict(list)
    for e in entities:
        if e.dxftype() == "INSERT":
            groups[e.dxf.name].append(e)
    return groups


def match_parts(entities, blocks, ignored, tolerance, issue):
    """Match complete, unambiguous groups in the anchor block coordinate system."""
    inserts = [e for e in entities if e.dxftype() == "INSERT" and e.mcount == 1
               and e.dxf.layer.casefold() not in ignored]
    claims = {}
    owners = Counter()
    for anchor in inserts:
        parts = blocks.get(anchor.dxf.name.casefold(), {}).get("parts", [])
        if not parts:
            continue
        members = [anchor.dxf.handle]
        for part in parts:
            expected = anchor.matrix44().transform((*part["offset"], 0))
            matches = [e.dxf.handle for e in inserts if e.dxf.handle not in members
                       and e.dxf.name.casefold() == part["block"].casefold()
                       and expected.distance(e.ocs().to_wcs(e.dxf.insert)) <= tolerance]
            if len(matches) != 1:
                issue("unmatched_valve_part", members + matches, part["block"], "blocking")
                break
            members.extend(matches)
        else:
            claims[anchor.dxf.handle] = members
            owners.update(members)
    accepted = {}
    for handle, members in claims.items():
        if any(owners[m] > 1 for m in members):
            issue("overlapping_valves", members, "Shared block", "blocking")
        else:
            accepted[handle] = members
    return accepted


def extract(path, rules_path):
    rules = load_rules(rules_path)
    tol = rules["snap_tolerance"]
    blocks = {k.casefold(): v for k, v in rules["blocks"].items()}
    layers = {k.casefold(): v for k, v in rules["pipe_layers"].items()}
    ignored = {k.casefold() for k in rules.get("ignore_layers", [])}
    tag_keys = {k.casefold() for k in rules.get("tag_attributes", ["TAG"])}
    path = Path(path)
    doc = ezdxf.readfile(path)
    audit = doc.audit()
    result = {
        "schema_version": 1, "status": "draft", "source": {
            "filename": path.name, "sha256": sha256(path.read_bytes()).hexdigest(),
            "rules_sha256": sha256(Path(rules_path).read_bytes()).hexdigest(),
            "insunits": doc.units, "snap_tolerance": tol,
        },
        "objects": [], "pipes": [], "links": [], "findings": [],
        "ignored_entities": {}, "unprocessed_entities": {}, "text_candidates": [],
    }
    findings = result["findings"]
    def issue(code, handles, detail, severity="review"):
        findings.append(dict(code=code, handles=list(handles), detail=detail, severity=severity))

    if audit.errors or audit.fixes:
        issue("dxf_audit", [], f"{len(audit.errors)} errors, {len(audit.fixes)} fixes; audit may modify loaded data", "blocking")
    for layout in doc.layouts:
        if not layout.is_modelspace and len(layout):
            issue("paper_space", [], f"Layout {layout.name} not processed")
    excluded, unsupported = Counter(), Counter()
    entities = list(doc.modelspace())
    groups = match_parts(entities, blocks, ignored, tol, issue)
    consumed = {member for group in groups.values() for member in group[1:]}
    for name,members,bounds in outlines(entities,ignored):
        rule = blocks.get(name.casefold())
        if not rule or rule["class"] != "Tank" or not rule.get("ports"):
            continue
        anchor = members[0]
        x,y = bounds[:2]
        ports = [{"id":f"o:{anchor}:{key}","name":key,
                  "point":point((x+u,y+v,0)), "medium":rule.get("port_media",{}).get(key)}
                 for key,(u,v) in sorted(rule["ports"].items())]
        result["objects"].append(dict(id=f"o:{anchor}", handle=anchor, block=name,
            layer=doc.entitydb[anchor].dxf.layer, tag=None, tag_candidates=[], dexpi_class="Tank",
            category="equipment", position=[x,y], ports=ports, rotation=0, opc=None,
            states={}, source_handles=members, bounds=bounds))
        consumed.update(members)
        issue("review_tank_outline",members,"Confirm equipment identity and port locations")
    for e in entities:
        handle = e.dxf.handle
        if handle in consumed:
            continue
        kind = e.dxftype()
        layer = e.dxf.layer
        if layer.casefold() in ignored:
            excluded[f"{layer}/{kind}"] += 1
            continue
        if kind == "INSERT":
            rule = blocks.get(e.dxf.name.casefold())
            if rule and rule.get("parts") and handle not in groups:
                continue
            if not rule:
                issue("unknown_block", [handle], e.dxf.name)
                continue
            try:
                if e.mcount != 1:
                    raise ValueError("Multiple inserts (MINSERT) not supported")
                # Rule port coordinates are relative to the block's own coordinate system,
                # not to its insertion base point. matrix44 includes base, scale, rotation, OCS.
                matrix = e.matrix44()
                point(matrix.transform((0, 0, 0)))
                point(matrix.transform((1, 0, 0)))
                point(matrix.transform((0, 1, 0)))
                ports = [{"id": f"o:{handle}:{name}", "name": name,
                          "point": point(matrix.transform((*coords, 0))), "medium": rule.get("port_media",{}).get(name)}
                         for name, coords in sorted(rule.get("ports", {}).items())]
                position = point(e.ocs().to_wcs(e.dxf.insert))
            except (ValueError, ArithmeticError) as exc:
                issue("unsupported_insert", [handle], str(exc), "blocking")
                continue
            tags = [a.dxf.text.strip() for a in e.attribs if a.dxf.layer.casefold() not in ignored and a.dxf.tag.casefold() in tag_keys and a.dxf.text.strip()]
            unique = set(tags)
            tag = tags[0] if tags and len(unique) == 1 and TAG.fullmatch(tags[0]) else None
            opc = None
            if CLASSES[rule["class"]] == "connector":
                def attribute(key):
                    values = {a.dxf.text.strip() for a in e.attribs if a.dxf.layer.casefold() not in ignored and a.dxf.tag.casefold() == key.casefold() and a.dxf.text.strip()}
                    return next(iter(values)) if len(values) == 1 else None
                opc = {"direction": "in" if rule["class"] == "FlowInPipeOffPageConnector" else "out",
                       "code": attribute(rule["code_attribute"]),
                       "drawing": attribute(rule.get("drawing_attribute", ""))}
                if not opc["code"]:
                    issue("missing_offpage_code", [handle], e.dxf.name)
                tag = None
            if CLASSES[rule["class"]] != "instrument" and not ports:
                issue("no_port_rules", [handle], e.dxf.name)
            result["objects"].append(dict(id=f"o:{handle}", handle=handle, block=e.dxf.name,
                layer=layer, tag=tag, tag_candidates=tags, dexpi_class=rule["class"],
                category=CLASSES[rule["class"]], position=position, ports=ports,
                rotation=e.dxf.rotation, opc=opc, states=rule.get("states", {}),
                source_handles=groups.get(handle, [handle])))
        elif kind in ("LINE", "LWPOLYLINE") and layer.casefold() in layers:
            try:
                if kind == "LINE":
                    vertices = [point(e.dxf.start), point(e.dxf.end)]
                else:
                    if e.closed or any(b != 0 for *_, b in e.get_points("xyb")):
                        raise ValueError("Closed or curved polylines not supported")
                    vertices = [point(v) for v in e.vertices_in_wcs()]
                if len(vertices) < 2 or any(math.dist(a, b) <= tol for a, b in zip(vertices, vertices[1:])):
                    raise ValueError("Degenerate/short segment (relative to snap tolerance)")
                if math.dist(vertices[0], vertices[-1]) <= tol:
                    raise ValueError("Closed pipe path not supported")
            except (ValueError, ArithmeticError) as exc:
                issue("unsupported_pipe_geometry", [handle], str(exc), "blocking")
                continue
            result["pipes"].append(dict(id=f"p:{handle}", handle=handle, layer=layer,
                network_group=layers[layer.casefold()], vertices=vertices,
                endpoints=[f"p:{handle}:start", f"p:{handle}:end"]))
        elif kind in ("TEXT", "MTEXT"):
            value = (e.dxf.text if kind == "TEXT" else e.plain_text()).strip()
            if TAG.fullmatch(value):
                result["text_candidates"].append(dict(handle=handle, text=value, layer=layer))
        else:
            unsupported[f"{layer}/{kind}"] += 1
            if layer.casefold() in layers:
                issue("unsupported_pipe_entity", [handle], f"{layer}/{kind}", "blocking")
    result["ignored_entities"] = dict(excluded)
    result["unprocessed_entities"] = dict(unsupported)
    for key, count in sorted(unsupported.items()):
        issue("unprocessed_geometry", [], f"{key}: {count}")
    if rules.get("text_tag_rules"):
        from .text_tags import associate
        associate(doc,result,rules["text_tag_rules"],issue)
    for t in result["text_candidates"]:
        if "object_id" not in t:
            issue("unassigned_text_tag",[t["handle"]],t["text"])
    for obj in result["objects"]:
        if not obj["tag"] and not obj["opc"] and "bounds" not in obj:
            issue("missing_or_ambiguous_tag",[obj["handle"]],repr(obj["tag_candidates"]),"blocking")
    tag_groups = defaultdict(list)
    for obj in result["objects"]:
        if obj["tag"]:
            # Hyphenated and non-hyphenated spellings may refer to the same asset.
            tag_groups[obj["tag"].upper().replace("-", "")].append(obj)
    for tag, objs in tag_groups.items():
        if len(objs) > 1:
            issue("duplicate_tag", [o["handle"] for o in objs], tag, "blocking")
    # Some symbol families use only a subset of possible nozzles per instance.
    ends = sorted((xy[0],xy) for pipe in result["pipes"]
                  for xy in (pipe["vertices"][0],pipe["vertices"][-1]))
    def touches_end(port):
        x,y = port["point"]
        start = bisect_left(ends,(x-tol,))
        for i in range(start,len(ends)):
            if ends[i][0] > x+tol:
                break
            if math.dist((x,y),ends[i][1]) <= tol:
                return True
        return False
    for obj in result["objects"]:
        if blocks[obj["block"].casefold()].get("endpoint_ports_only"):
            obj["ports"] = [p for p in obj["ports"] if touches_end(p)]
            if not obj["ports"]:
                issue("no_matching_ports",[obj["handle"]],"No pipe ends at configured positions")
    gap = rules.get("crossing_gap_length",0)
    inserts = [list(e.ocs().to_wcs(e.dxf.insert))[:2] for e in entities
               if gap and e.dxftype()=="INSERT" and e.dxf.layer.casefold() not in ignored]
    _link(result, tol, issue, gap, inserts)
    result["summary"] = {
        "objects": len(result["objects"]), "tagged_objects": sum(o["tag"] is not None for o in result["objects"]),
        "pipes": len(result["pipes"]), "candidate_links": len(result["links"]),
        "findings": len(findings), "blocking_findings": sum(f["severity"] == "blocking" for f in findings),
    }
    return result


def _link(result, tol, issue, gap=0, inserts=()):
    """Only mutually unique matches. Never connect intersecting lines to one another.
    Pipe geometry is a path. No assumption of internal continuity inside equipment.
    """
    pts = {}
    for pipe in result["pipes"]:
        for eid, p in zip(pipe["endpoints"], (pipe["vertices"][0], pipe["vertices"][-1])):
            pts[eid] = (p, pipe["handle"], pipe["network_group"], "pipe")
    for obj in result["objects"]:
        for port in obj["ports"]:
            pts[port["id"]] = (port["point"], obj["handle"], port.get("medium"), "port")
    index = sorted((p[0][0], eid) for eid, p in pts.items())
    xs = [x for x, _ in index]
    def inrange(low, high):
        return (eid for _, eid in index[bisect_left(xs, low):bisect_right(xs, high)])
    blocked = set()
    duplicates = defaultdict(list)
    for p in result["pipes"]:
        shape = tuple(tuple(v) for v in p["vertices"])
        duplicates[(p["network_group"], min(shape, shape[::-1]))].append(p)
    for group in duplicates.values():
        if len(group) > 1:
            issue("duplicate_pipe", [p["handle"] for p in group], "Identical paths", "blocking")
            blocked.update(e for p in group for e in p["endpoints"])
    # Find endpoints/ports near the interior of a different straight segment.
    # An interior contact is never auto-split; a reviewer must resolve it.
    for pipe in result["pipes"]:
        for i, (a, b) in enumerate(zip(pipe["vertices"], pipe["vertices"][1:])):
            dx, dy = b[0]-a[0], b[1]-a[1]
            l2 = dx*dx + dy*dy
            for eid in inrange(min(a[0], b[0])-tol, max(a[0], b[0])+tol):
                p, handle, group, kind = pts[eid]
                if handle == pipe["handle"] or (kind == "pipe" and group != pipe["network_group"]):
                    continue
                t = ((p[0]-a[0])*dx + (p[1]-a[1])*dy)/l2
                if not 0 <= t <= 1:
                    continue
                q = [a[0]+t*dx, a[1]+t*dy]
                if math.dist(p, q) <= tol and math.dist(q, pipe["vertices"][0]) > tol and math.dist(q, pipe["vertices"][-1]) > tol:
                    if eid not in blocked:
                        issue("interior_contact", [handle, pipe["handle"]], f"{eid}: possible T-junction or overlap; not connected", "blocking")
                    blocked.add(eid)
                    blocked.update(pipe["endpoints"])
    candidates = {}
    for eid, (p, handle, group, kind) in pts.items():
        near = []
        for other in inrange(p[0]-tol, p[0]+tol):
            q, h, g, k = pts[other]
            if h == handle or (kind == k == "port") or math.dist(p, q) > tol:
                continue
            if group is not None and g is not None and g != group:
                issue("different_network_contact", [handle, h], f"{eid} / {other}: not connected")
                blocked.update((eid, other))
                continue
            near.append(other)
        candidates[eid] = near
    for eid, near in candidates.items():
        if len(near) > 1:
            blocked.update([eid, *near])
            issue("ambiguous_endpoint", [pts[eid][1], *(pts[n][1] for n in near)],
                  f"{eid}: multiple candidates {near}", "blocking")
    if gap:
        from .crossing_gaps import bridge
        bridge(result, pts, candidates, blocked, gap, tol, inserts, issue)
    for eid, near in sorted(candidates.items()):
        if eid in blocked:
            continue
        if not near:
            issue("open_endpoint", [pts[eid][1]], eid)
            continue
        other = near[0]
        if other not in blocked and candidates[other] == [eid] and eid < other:
            result["links"].append({"a": eid, "b": other,
                "distance": math.dist(pts[eid][0], pts[other][0]), "status": "candidate",
                "direction": None})
