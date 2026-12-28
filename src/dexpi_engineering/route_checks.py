"""Reviewed named legs and exact physical edge coverage checks per matrix case."""
from collections import Counter
from .eventlog import emit, traced

from .project import sheet_index, node, text


def ref_key(r):
    if not isinstance(r,dict):
        raise ValueError("Invalid edge reference")
    kind=r.get("kind")
    if kind=="pipe" and set(r)=={"kind","sheet","id"}:
        return (kind,text(r["sheet"],"sheet"),text(r["id"],"pipe ID"))
    if kind=="offpage" and set(r)=={"kind","id"}:
        return (kind,text(r["id"],"link ID"))
    raise ValueError("Use a sheet-scoped pipe or reviewed off-page link reference")


def validate_specs(project,matrix):
    checks=matrix.get("route_checks",[])
    if not isinstance(checks,list):
        raise ValueError("Route checks must be a list")
    if not checks:
        return
    index=sheet_index(project)
    edge_media={("pipe",s,e["id"]):e["svc"] for s,d in index.items() for e in d["edges"].values()}
    for l in project["links"]:
        c=index[l["out"]["sheet"]]["connectors"][(l["out"]["sheet"],l["out"]["item"])]
        edge_media[("offpage",l["id"])]=c["medium"]
    steps={s["id"]:{st["number"] for st in s["steps"]} for s in matrix["sequences"]}
    ids=set()
    for c in checks:
        cid=text(c["id"],"route check ID")
        text(c["name"],"route check name")
        if cid in ids:
            raise ValueError("Duplicate route check ID")
        ids.add(cid)
        medium=text(c["medium"],"route medium")
        if medium=="signal":
            raise ValueError("Signal is not a process medium")
        a,b=node(c["start"]),node(c["end"])
        if a==b or any(n[0] not in index or index[n[0]]["ports"].get(n)!=medium for n in (a,b)):
            raise ValueError("Route check endpoints must be distinct compatible ports")
        used=set()
        def refs(rows):
            if not isinstance(rows,list):
                raise ValueError("Expected edge reference list")
            for r in rows:
                k=ref_key(r)
                if edge_media.get(k)!=medium:
                    raise ValueError("Unknown or incompatible expected edge")
                if k in used:
                    raise ValueError("Edge belongs to more than one leg or common group")
                used.add(k)
        refs(c.get("common_edges",[]))
        legs={}
        if not isinstance(c.get("legs"),list) or not c["legs"]:
            raise ValueError("Define at least one named leg")
        for l in c["legs"]:
            lid=text(l["id"],"leg ID")
            text(l["name"],"leg name")
            if lid in legs or not l.get("edges"):
                raise ValueError("Leg must have a unique ID and at least one exclusive edge")
            refs(l["edges"]);legs[lid]=l
        case_ids=set()
        if not isinstance(c.get("cases"),list) or not c["cases"]:
            raise ValueError("Define at least one route check case")
        for case in c["cases"]:
            k=text(case["id"],"case ID")
            if k in case_ids:
                raise ValueError("Duplicate case ID")
            case_ids.add(k)
            expected=case["expected_legs"]
            if not isinstance(expected,list) or len(set(expected))!=len(expected) or not set(expected)<=set(legs):
                raise ValueError("Unknown or duplicate expected leg")
            choice=case["selected_steps"]
            if not isinstance(choice,list) or not choice:
                raise ValueError("Each route case needs at least one sequence step")
            chosen=set()
            for s in choice:
                sid=s["sequence"];n=s["step"]
                if sid in chosen or type(n) is not int or sid not in steps or n not in steps[sid]:
                    raise ValueError("Invalid or conflicting route case step selection")
                chosen.add(sid)


@traced("route_checks")
def run_checks(project,matrix):
    from .activation import validate_matrix
    from .routes import find_route, edge_ref
    validate_matrix(project,matrix)
    results=[]
    for check in matrix.get("route_checks",[]):
        legs={l["id"]:l["edges"] for l in check["legs"]}
        for case in check["cases"]:
            expected=set()
            if case["expected_legs"]:
                expected.update(ref_key(r) for r in check.get("common_edges",[]))
                for lid in case["expected_legs"]:
                    expected.update(ref_key(r) for r in legs[lid])
            r=find_route(project,check["start"],check["end"],check["medium"],matrix,case["selected_steps"])
            actual={ref_key(edge_ref(e)) for e in r["route_edges"]}
            missing,unexpected=expected-actual,actual-expected
            calculated=[]
            partial=[]
            for lid,refs in legs.items():
                group={ref_key(e) for e in refs}
                if group<=actual:
                    calculated.append(lid)
                elif group&actual:
                    partial.append(lid)
            def unpack(k):
                return {"kind":"pipe","sheet":k[1],"id":k[2]} if k[0]=="pipe" else {"kind":"offpage","id":k[1]}
            uncertain=any(w["code"] in ("conditional_activation_not_evaluated","unknown_port_state","one_way_path_requires_direction") for w in r["warnings"])
            unexpected_connectivity=not case["expected_legs"] and r["found"]
            status="fail" if unexpected or unexpected_connectivity or (missing and not uncertain) else "indeterminate" if uncertain else "pass"
            emit("route_case_checked","INFO" if status=="pass" else "WARNING",outcome=status,findings=len(missing)+len(unexpected)+int(unexpected_connectivity))
            results.append({"check_id":check["id"],"name":check["name"],"case_id":case["id"],"status":status,
                            "selected_steps":case["selected_steps"],"expected_legs":case["expected_legs"],
                            "start":check["start"],"end":check["end"],"medium":check["medium"],
                            "calculated_legs":calculated,"partial_legs":partial,
                            "missing_edges":[unpack(k) for k in sorted(missing)],
                            "unexpected_edges":[unpack(k) for k in sorted(unexpected)],
                            "found":r["found"],"unexpected_connectivity":unexpected_connectivity,"route_count":r["route_count"],
                            "route_edges":r["route_edges"],"route_internal_groups":r["route_internal_groups"],"reachable_outside_route":r["reachable_outside_route"],
                            "warnings":r["warnings"]})
    return {"status":"draft","cases":len(results),"counts":dict(Counter(r["status"] for r in results)),
            "results":results,"limitations":"Pass means edge coverage matches the reviewed expected legs under declared states, not actual flow or safety."}
