"""Explicit comparisons and conservative matrix migration between project revisions."""
from copy import deepcopy
from .corrections import digest
from .project import validate, text
from .activation import validate_matrix


def changes(old,new):
    a,b=set(old),set(new)
    return {"added":sorted(b-a),"removed":sorted(a-b),
            "changed":sorted(k for k in a&b if digest(old[k])!=digest(new[k]))}


def compare(old,new):
    r,s=validate(old),validate(new)
    if old["project_id"]!=new["project_id"]:
        raise ValueError("Compare revisions of the same project ID")
    sheets=changes(old["sheets"],new["sheets"])
    details=[]
    for sheet in sheets["changed"]:
        a=old["sheets"][sheet]["context"];b=new["sheets"][sheet]["context"]
        items=changes(a["model"]["items"],b["model"]["items"])
        ports=changes(a["port_state_model"]["items"],b["port_state_model"]["items"])
        edges=changes({e["id"]:e for e in a["model"]["conns"]},{e["id"]:e for e in b["model"]["conns"]})
        details.append({"sheet":sheet,"objects":items,"port_state_definitions":ports,"connections":edges,
                        "supplied_context_changed":digest(a.get("supplied_context",{}))!=digest(b.get("supplied_context",{})),
                        "old_source_id":a["source_id"],"new_source_id":b["source_id"]})
    links=changes({l["id"]:l for l in old["links"]},{l["id"]:l for l in new["links"]})
    return {"status":"draft","project_id":old["project_id"],"old_revision":old["revision"],"new_revision":new["revision"],
            "old_sha256":r["sha256"],"new_sha256":s["sha256"],
            "direct_successor":new.get("previous_sha256")==r["sha256"],
            "sheets":sheets,"sheet_details":details,"links":links,
            "matrix_review_required":r["sha256"]!=s["sha256"]}


def rebind_matrix(old,new,matrix,reason):
    """Only migrate if every referenced sheet is byte-for-byte identical.

    This is still an explicit reviewed copy; changed topology can alter routes
    even if commanded port states on existing equipment remain the same.
    """
    report=compare(old,new)
    validate_matrix(old,matrix)
    text(reason,"matrix migration reason",4000)
    if report["old_sha256"]==report["new_sha256"]:
        raise ValueError("Matrix already belongs to this project revision")
    refs={a["sheet"] for seq in matrix["sequences"] for step in seq["steps"] for a in step["activations"]}
    refs.update(m["sheet"] for m in matrix.get("feedback_mappings",[]))
    for rule in matrix.get("isolation_checks",[]):
        refs.update((rule["start"]["sheet"],rule["end"]["sheet"]))
    old_links={l["id"]:l for l in old["links"]};new_links={l["id"]:l for l in new["links"]}
    for check in matrix.get("route_checks",[]):
        refs.update((check["start"]["sheet"],check["end"]["sheet"]))
        for r in check.get("common_edges",[])+[r for l in check["legs"] for r in l["edges"]]:
            if r["kind"]=="pipe":
                refs.add(r["sheet"])
            else:
                if old_links.get(r["id"])!=new_links.get(r["id"]):
                    raise ValueError("Referenced off-page link changed; review route checks manually")
                link=old_links[r["id"]];refs.update((link["out"]["sheet"],link["in"]["sheet"]))
    for sheet in refs:
        if sheet not in new["sheets"] or old["sheets"][sheet]["sha256"]!=new["sheets"][sheet]["sha256"]:
            raise ValueError(f"Referenced drawing changed or was removed: {sheet}; review its activation rows manually")
    result=deepcopy(matrix)
    result["project_sha256"]=report["new_sha256"]
    result["review_provenance"]={"prior_matrix_sha256":digest(matrix),"prior_project_sha256":report["old_sha256"],
                                 "reason":reason,"routes_require_review":True}
    validate_matrix(new,result)
    return result
