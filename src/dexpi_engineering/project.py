"""Immutable multi-drawing draft projects and explicit off-page connector reviews.

A node is identified by sheet, source item ID and port, never by tag alone.
Matching metadata produces candidates, not an engineering-approved connection.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import json

from .corrections import digest

FORMAT = "dexpi-engineering-project"
PATCH_FORMAT = "dexpi-project-link-review"
SIDES = ("from", "to")


def key(value):
    """Normalize identifiers for candidate comparison, not for identity."""
    return str(value).strip().casefold() if value is not None else ""


def text(value, label, max_size=500):
    if not isinstance(value, str) or not value.strip() or len(value) > max_size:
        raise ValueError(f"Invalid {label}")
    return value


def endpoint(sheet, item, port):
    return {"sheet": sheet, "item": item, "port": port}


def node(ref):
    return (ref["sheet"], ref["item"], ref["port"])


def read(path):
    path = Path(path)
    if path.stat().st_size > 200 * 1024 * 1024:
        raise ValueError("JSON input exceeds 200 MiB")
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    """Never overwrite the original project."""
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with Path(path).open("x", encoding="utf-8") as file:
        file.write(payload + "\n")


def inspect_sheet(context):
    if context.get("schema_version") != 1 or context.get("status") != "draft":
        raise ValueError("Expected a version 1 draft process context")
    text(context["source_id"], "source ID")
    model, shell = context["model"], context["port_state_model"]
    sheet = str(model["sheet"])
    text(sheet, "sheet ID")
    if sheet != str(shell["tekening"]) or set(model["items"]) != set(shell["items"]):
        raise ValueError(f"Model/shell item sets or drawing numbers do not match: {sheet}")
    if set(model["items"]) & set(model["instruments"]):
        raise ValueError(f"Overlapping item and instrument identities: {sheet}")
    ports, incidence, edges, findings = {}, defaultdict(list), {}, []
    for item, spec in shell["items"].items():
        for p in spec["poorten"]:
            name = text(p["naam"], "port name")
            n = (sheet, item, name)
            if n in ports:
                raise ValueError(f"Duplicate port: {n}")
            ports[n] = text(p["medium"], "port medium")
    rows = {e["id"]: e for e in shell["verbindingen"]}
    if len(rows) != len(shell["verbindingen"]):
        raise ValueError(f"Duplicate shell edge: {sheet}")
    for e in model["conns"]:
        eid = text(e["id"], "edge ID")
        if eid in edges or eid not in rows:
            raise ValueError(f"Missing or duplicate edge: {sheet}/{eid}")
        q = rows[eid]
        if (e["from"], e["to"], e["svc"], e["dir"]) != (q["van"], q["naar"], q["medium"], q["richting"]):
            raise ValueError(f"Model/shell edge mismatch: {sheet}/{eid}")
        edges[eid] = e
        for side in SIDES:
            r = e[side]
            i, p = r["item"], r["port"]
            n = (sheet, i, p)
            m = e["svc"]
            incidence[n].append((eid, side, m))
            if i.startswith("OPEN:"):
                findings.append({"code":"open_endpoint","sheet":sheet,"edge":eid,"side":side,"medium":m})
            elif i.startswith("J:"):
                if p is not None:
                    raise ValueError(f"Junction must not have a named port: {n}")
            elif n not in ports:
                if m != "signal":
                    findings.append({"code":"unknown_physical_port","sheet":sheet,"edge":eid,"side":side,"item":i,"port":p})
            elif ports[n] != m:
                findings.append({"code":"port_medium_mismatch","sheet":sheet,"edge":eid,"side":side,"item":i,"port":p})
    if set(edges) != set(rows):
        raise ValueError(f"Model/shell edge sets mismatch: {sheet}")
    for n, refs in incidence.items():
        if n[1].startswith("J:") and len({r[2] for r in refs})>1:
            findings.append({"code":"mixed_medium_junction","sheet":sheet,"item":n[1]})
        if n in ports and len([r for r in refs if r[2] != "signal"])>1:
            findings.append({"code":"shared_named_port","sheet":sheet,"item":n[1],"port":n[2]})
    connectors = {}
    for item, obj in model["items"].items():
        if obj["cat"] != "connector":
            continue
        opc = obj.get("opc") or {}
        direction = opc.get("direction")
        refs = [(n,r) for n, rr in incidence.items() if n[1]==item for r in rr if r[2]!="signal"]
        # A usable connector has exactly one local incident physical edge on a declared matching port.
        valid = (direction in ("in","out") and len(refs)==1 and
                 refs[0][0] in ports and ports[refs[0][0]]==refs[0][1][2] and
                 refs[0][1][1]==("from" if direction=="in" else "to"))
        record = {"sheet":sheet,"item":item,"port":refs[0][0][2] if valid else None,
                  "direction":direction,"medium":refs[0][1][2] if valid else None,
                  "code":opc.get("code"),"drawing":opc.get("drawing"),"usable":valid}
        connectors[(sheet,item)] = record
        if not valid:
            findings.append({"code":"unusable_offpage_connector","sheet":sheet,"item":item})
    return {"sheet":sheet,"ports":ports,"edges":edges,"incidence":incidence,
            "connectors":connectors,"findings":findings}


def create(project_id, contexts):
    text(project_id, "project ID")
    sheets={}
    for c in contexts:
        s=inspect_sheet(c)["sheet"]
        if s in sheets:
            raise ValueError(f"Duplicate sheet ID: {s}")
        sheets[s]={"sha256":digest(c),"context":deepcopy(c)}
    if not sheets:
        raise ValueError("At least one drawing is required")
    result={"format":FORMAT,"schema_version":1,"status":"draft","project_id":project_id,
            "revision":1,"sheets":sheets,"links":[]}
    validate(result)
    return result


def sheet_index(project):
    if (project.get("format")!=FORMAT or project.get("schema_version")!=1 or
            project.get("status")!="draft" or type(project.get("revision")) is not int or
            project["revision"]<1 or not isinstance(project.get("sheets"),dict) or not project["sheets"]):
        raise ValueError("Invalid draft project")
    text(project["project_id"], "project ID")
    index={}
    for s,record in project["sheets"].items():
        c=record["context"]
        if digest(c)!=record["sha256"]:
            raise ValueError(f"Sheet revision integrity check failed: {s}")
        data=inspect_sheet(c)
        if s!=data["sheet"]:
            raise ValueError(f"Sheet ID mismatch: {s}")
        index[s]=data
    return index


def link_pair(index, a, b):
    try:
        x=index[a["sheet"]]["connectors"][(a["sheet"],a["item"])]
        y=index[b["sheet"]]["connectors"][(b["sheet"],b["item"])]
    except KeyError as exc:
        raise ValueError("Unknown off-page connector") from exc
    if (a["sheet"]==b["sheet"] or not x["usable"] or not y["usable"] or
            x["direction"]!="out" or y["direction"]!="in" or x["medium"]!=y["medium"] or
            a.get("port")!=x["port"] or b.get("port")!=y["port"]):
        raise ValueError("Link requires different sheets, usable OUT/IN connectors and identical medium")
    return x,y


def validate(project):
    index=sheet_index(project)
    findings=[f for d in index.values() for f in d["findings"]]
    connectors={k:v for d in index.values() for k,v in d["connectors"].items()}
    used, ids=set(),set()
    for link in project["links"]:
        lid=text(link["id"],"link ID")
        text(link["note"],"review reason",4000)
        if lid in ids:
            raise ValueError("Duplicate link ID")
        ids.add(lid)
        a,b=link["out"],link["in"]
        x,y=link_pair(index,a,b)
        if node(a) in used or node(b) in used:
            raise ValueError("An off-page connector can have only one inter-sheet link")
        used.update((node(a),node(b)))
        expected={s:project["sheets"][s]["sha256"] for s in (a["sheet"],b["sheet"])}
        if link["sheet_revisions"]!=expected:
            raise ValueError(f"Link requires a new review after its source sheet changed: {lid}")
        if not key(x["code"]) or key(x["code"])!=key(y["code"]):
            findings.append({"code":"manual_connector_code_difference","link":lid})
        for a1,b1 in ((x,y),(y,x)):
            if key(a1["drawing"]) and key(a1["drawing"])!=key(b1["sheet"]):
                findings.append({"code":"connector_drawing_reference_difference","link":lid,"sheet":a1["sheet"]})
    tags=defaultdict(list)
    for s,r in project["sheets"].items():
        for item, obj in r["context"]["model"]["items"].items():
            if obj.get("tag"):
                tags[key(obj["tag"]).replace("-","")].append({"sheet":s,"item":item})
    for tag, refs in tags.items():
        if len(refs)>1:
            findings.append({"code":"duplicate_tag_across_project","tag":tag,"references":refs})
    for c in connectors.values():
        if c["usable"] and node(c) not in used:
            findings.append({"code":"unlinked_offpage_connector","sheet":c["sheet"],"item":c["item"]})
    return {"status":"draft","project_id":project["project_id"],"revision":project["revision"],
            "sha256":digest(project),"sheets":len(index),"items":sum(len(r["context"]["model"]["items"]) for r in project["sheets"].values()),
            "physical_edges":sum(sum(e["svc"]!="signal" for e in i["edges"].values()) for i in index.values()),
            "offpage_connectors":len(connectors),"links":len(project["links"]),
            "findings":findings,"connectors":list(connectors.values())}


def candidates(project):
    report=validate(project)
    used={node(r) for l in project["links"] for r in (l["out"],l["in"])}
    pool=[c for c in report["connectors"] if c["usable"] and node(c) not in used]
    result=[]
    for a in pool:
        if a["direction"]!="out" or not key(a["code"]):
            continue
        for b in pool:
            if (b["direction"]!="in" or a["sheet"]==b["sheet"] or a["medium"]!=b["medium"]
                    or key(a["code"])!=key(b["code"])):
                continue
            if (key(a["drawing"]) and key(a["drawing"])!=key(b["sheet"])) or (key(b["drawing"]) and key(b["drawing"])!=key(a["sheet"])):
                continue
            result.append({"out":endpoint(a["sheet"],a["item"],a["port"]),"in":endpoint(b["sheet"],b["item"],b["port"]),
                           "medium":a["medium"],"code":a["code"],"evidence":"exact code, compatible direction and medium; references not contradictory"})
    count=Counter(node(r) for c in result for r in (c["out"],c["in"]))
    for c in result:
        c["ambiguous"]=any(count[node(r)]>1 for r in (c["out"],c["in"]))
    return result


def apply_links(project, proposal):
    """Apply a revision-bound review; results remain draft and original remains unchanged."""
    validate(project)
    if (proposal.get("format")!=PATCH_FORMAT or proposal.get("schema_version")!=1 or
            proposal.get("base_sha256")!=digest(project) or not isinstance(proposal.get("actions"),list) or not proposal["actions"]):
        raise ValueError("Link proposal does not match project revision")
    result=deepcopy(project)
    index=sheet_index(result)
    for action in proposal["actions"]:
        lid=text(action["id"],"link ID")
        note=text(action["note"],"review reason",4000)
        if action["kind"]=="disconnect":
            if not any(l["id"]==lid for l in result["links"]):
                raise ValueError(f"Unknown link: {lid}")
            result["links"]=[l for l in result["links"] if l["id"]!=lid]
        elif action["kind"]=="connect":
            a,b=action["out"],action["in"]
            link_pair(index,a,b)
            result["links"].append({"id":lid,"out":deepcopy(a),"in":deepcopy(b),"note":note,
                                     "sheet_revisions":{s:result["sheets"][s]["sha256"] for s in (a["sheet"],b["sheet"])}})
        else:
            raise ValueError("Unknown link action")
        validate(result)
    result["revision"]+=1
    result["previous_sha256"]=digest(project)
    result["review_actions"]=deepcopy(proposal["actions"])
    validate(result)
    return result


def add_sheet(project, context, replace=False):
    validate(project)
    sheet=inspect_sheet(context)["sheet"]
    present=sheet in project["sheets"]
    if present!=replace:
        raise ValueError("Use add for a new sheet or replace for an existing sheet")
    result=deepcopy(project)
    if present and any(sheet in (l["out"]["sheet"],l["in"]["sheet"]) for l in result["links"]):
        raise ValueError("Disconnect affected links in a reviewed revision before replacing this sheet")
    result["sheets"][sheet]={"sha256":digest(context),"context":deepcopy(context)}
    result["revision"]+=1
    result["previous_sha256"]=digest(project)
    result["review_actions"]=[{"kind":"replace_sheet" if replace else "add_sheet","sheet":sheet}]
    validate(result)
    return result
