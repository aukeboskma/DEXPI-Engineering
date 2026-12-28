"""Offline batch DXF import. Recognized geometry is a draft, never approved topology."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import json
from hashlib import sha256

from . import project, eventlog
from .extract import extract, inventory, load_rules
from .cad_view import cad_view
from .connection_editor import write_editor

KINDS = {"Tank":"tank", "CentrifugalPump":"centrifugal_pump", "HeatExchanger":"heat_exchanger",
         "OperatedValve":"on_off_valve", "ButterflyValve":"butterfly_valve"}
MAX_DXF = 100 * 1024 * 1024


def drawings(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError("Select an existing DXF folder")
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.casefold()==".dxf"),
                  key=lambda p:(p.name.casefold(),p.name))


def inspect_drawing(path):
    if Path(path).stat().st_size > MAX_DXF:
        raise ValueError("DXF exceeds 100 MiB")
    return inventory(path)


def to_context(draft, sheet):
    """Translate only mutually unique extractor endpoint candidates to draft edges."""
    items, specs, instruments, conns, unresolved = {}, {}, {}, [], []
    objects = {o["id"]:o for o in draft["objects"]}
    port_owner = {p["id"]:(o,p) for o in objects.values() for p in o["ports"]}
    pipe_owner = {e:p for p in draft["pipes"] for e in p["endpoints"]}
    matches = {}
    extensions = {}
    for link in draft["links"]:
        a,b = link["a"],link["b"]
        if a in matches or b in matches:
            raise ValueError("Nonunique extraction candidate")
        matches[a],matches[b]=b,a
        if link.get("kind")=="crossing_gap":
            target=pipe_owner[b]
            extensions[a]=target["vertices"][0 if target["endpoints"][0]==b else -1]
    for oid,o in objects.items():
        x,y=o["position"]
        pts=[o["position"]]+[p["point"] for p in o["ports"]]
        bb=[min(p[0] for p in pts)-1,min(p[1] for p in pts)-1,max(p[0] for p in pts)+1,max(p[1] for p in pts)+1]
        bb=o.get("bounds",bb)
        if o["category"]=="instrument":
            # Use tag only if unique; preserve source handle in the sidecar.
            key=o["tag"] if o["tag"] and sum(v["tag"]==o["tag"] for v in objects.values())==1 else oid
            instruments[key]={"tag":o["tag"],"bb":bb}
            continue
        items[oid]={"cat":o["category"],"kind":KINDS.get(o["dexpi_class"]),"tag":o["tag"],"bb":bb}
        if o.get("opc"):
            items[oid]["opc"]=o["opc"]
        ports=[]
        for p in o["ports"]:
            peer=pipe_owner.get(matches.get(p["id"]))
            medium=p.get("medium") or (peer["network_group"] if peer else "unknown")
            ports.append({"naam":p["name"],"medium":medium,"xy":p["point"]})
        specs[oid]={"poorten":ports,"standen":deepcopy(o.get("states", {}))}
    def end(e, xy):
        peer=matches.get(e)
        if peer in port_owner:
            o,p=port_owner[peer]
            return {"item":o["id"],"port":p["name"]}
        if peer in pipe_owner:
            # One structural junction for the two mutually matched ends, not a T.
            return {"item":"J:"+sha256("\0".join(sorted((e,peer))).encode()).hexdigest()[:20],"port":None}
        # Anchor names must survive the existing correction editor's rsplit.
        anchor=e.replace(":","-")
        unresolved.append([anchor,xy])
        return {"item":"OPEN:"+anchor,"port":None}
    for pipe in draft["pipes"]:
        points=deepcopy(pipe["vertices"])
        a,b=[end(e,xy) for e,xy in zip(pipe["endpoints"],(points[0],points[-1]))]
        first,last=pipe["endpoints"]
        if first in extensions:
            points.insert(0,list(extensions[first]))
        if last in extensions:
            points.append(list(extensions[last]))
        da=(items.get(a["item"],{}).get("opc") or {}).get("direction")
        db=(items.get(b["item"],{}).get("opc") or {}).get("direction")
        # Structural orientation for explicitly configured off-page references only.
        if (da=="out" or db=="in") and not (da=="in" or db=="out"):
            a,b=b,a
            points.reverse()
        conns.append({"id":pipe["id"],"from":a,"to":b,"svc":pipe["network_group"],"dir":None,"geom":points})
    model={"sheet":sheet,"items":items,"instruments":instruments,"conns":conns,"unresolved":unresolved}
    shell={"tekening":sheet,"items":specs,"verbindingen":[{"id":e["id"],"van":e["from"],"naar":e["to"],
                         "medium":e["svc"],"richting":e["dir"]} for e in conns]}
    context={"schema_version":1,"status":"draft","source_id":draft["source"]["sha256"],"model":model,
             "port_state_model":shell,"supplied_context":{"dxf_import":{"source":draft["source"],
             "summary":draft["summary"],"findings":draft["findings"],"candidate_links":draft["links"],
             "objects":draft["objects"],"recognition":"provisional_geometry"}}}
    project.inspect_sheet(context)
    return context


def import_folder(folder, rules, out, project_id, progress=None):
    """Import independently; preserve per-file evidence and never overwrite."""
    paths=drawings(folder)
    if not paths:
        raise ValueError("No DXF files found in the selected folder")
    if len({p.stem.casefold() for p in paths})!=len(paths):
        raise ValueError("Duplicate drawing names (case-insensitive)")
    project.text(project_id,"project ID")
    load_rules(rules)
    rules_data=Path(rules).read_bytes()
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    (out/"recognition-rules.json").write_bytes(rules_data)
    contexts, rows = [], []
    for i,path in enumerate(paths,1):
        row={"file":path.name,"sheet":path.stem}
        if progress: progress(i,len(paths),row.copy() | {"status":"processing"})
        try:
            if path.stat().st_size>MAX_DXF:
                raise ValueError("DXF exceeds 100 MiB")
            draft=extract(path,out/"recognition-rules.json")
            if not draft["objects"] and not draft["pipes"]:
                raise ValueError("No recognized objects or pipes; inspect recognition rules")
            context=to_context(draft,path.stem)
            dest=out/"drawings"/f"{i:04d}"
            dest.mkdir(parents=True)
            project.write(dest/"extraction.json",draft)

            # Offline local correction proposal editor. Actual XML validation is separate.
            ledger={"findings":draft["findings"],"summary":{"mapped_partial":sum(
                any(e[s]["item"].startswith("OPEN:") for s in ("from","to")) for e in context["model"]["conns"])}}
            try:
                cad = cad_view(path, json.loads(rules_data).get("ignore_layers", []))
            except Exception:
                cad = None
                ledger["findings"].append({"code":"cad_render_failed","detail":"CAD rendering failed"})
            if cad:
                context["supplied_context"]["dxf_import"]["cad"] = cad
                context["supplied_context"]["dxf_import"]["rules"] = json.loads(rules_data)
            project.write(dest/"process-context.json",context)
            write_editor(dest/"connection-review.html",context,ledger,cad=cad)
            contexts.append(context)
            row.update(status="review" if draft["findings"] else "imported",summary=draft["summary"],directory=dest.relative_to(out).as_posix())
            eventlog.emit("dxf_sheet_imported",action="folder-import",findings=len(draft["findings"]))
        except Exception as exc:
            row.update(status="failed",error=f"{type(exc).__name__}: {exc}")
            eventlog.emit("dxf_sheet_import_failed","ERROR",action="folder-import",error_type=type(exc).__name__)
        rows.append(row)
        if progress: progress(i,len(paths),row.copy())
        # Keep a checkpoint after every file; never mark unfinished files imported.
        (out/"import-progress.json").write_text(json.dumps({"total":len(paths),"files":rows},indent=2,ensure_ascii=False),encoding="utf-8")
    result={"format":"dexpi-folder-import","status":"partial" if len(contexts)!=len(paths) else "draft",
            "total":len(paths),"imported":len(contexts),"failed":len(paths)-len(contexts),"files":rows}
    if contexts:
        draft_project=project.create(project_id,contexts)
        project.write(out/"project.json",draft_project)
        result["project"]="project.json"
        result["project_summary"]=project.validate(draft_project)
    else:
        result["status"]="failed"
    project.write(out/"import-report.json",result)
    eventlog.audit("dxf_folder_imported",action="folder-import",count=len(contexts),output_written=bool(contexts))
    return result
