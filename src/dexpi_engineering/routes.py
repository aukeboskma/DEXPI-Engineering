"""Conservative structural connectivity and expected port-state route queries.

Piping endpoint order is not reliable physical direction. This graph establishes
connectivity only, not pressure, flow, sterility, hydraulic capacity or safety.
"""
from collections import defaultdict, deque
from itertools import combinations

from .project import validate, sheet_index, endpoint, node
from .activation import selections


def graph(project, medium, states=None):
    """Build a port graph with no unreviewed cross-sheet edges or inferred internal paths."""
    validate(project)
    index=sheet_index(project)
    adjacency=defaultdict(list)
    warnings=[]
    states=states or {}
    if medium=="signal":
        raise ValueError("Signal connections are not process routes")

    def add(a,b,kind,**meta):
        entry={"kind":kind,**meta}
        adjacency[a].append((b,entry))
        adjacency[b].append((a,entry))

    for sheet,data in index.items():
        # Keep all declared compatible ports visible, including isolated ports.
        for n,m in data["ports"].items():
            if m==medium:
                adjacency[n]
        def usable(n):
            if n[1].startswith("J:"):
                return {r[2] for r in data["incidence"][n]}=={medium}
            if n[1].startswith("OPEN:"):
                return False
            # A shared named port is ambiguous: do not use it as an implicit junction.
            return data["ports"].get(n)==medium and len([r for r in data["incidence"][n] if r[2]!="signal"])<=1
        for eid,e in data["edges"].items():
            if e["svc"]!=medium:
                continue
            a,b=((sheet,e[s]["item"],e[s]["port"]) for s in ("from","to"))
            if usable(a) and usable(b):
                add(a,b,"pipe",sheet=sheet,id=eid,direction_evidence=e.get("dir"))
        shell=project["sheets"][sheet]["context"]["port_state_model"]
        for item,spec in shell["items"].items():
            definitions=spec.get("standen") or {}
            permanent=[k for k in ("always","altijd") if k in definitions]
            selected=states.get((sheet,item))
            names=list(permanent)
            if selected and not selected["conditional"] and selected.get("state") is not None:
                names.append(selected["state"])
            for state in dict.fromkeys(names):
                # The supplied state format contains unordered port groups. A one-way
                # path cannot be reconstructed from them; fail closed.
                if any(word in state.casefold() for word in ("1 richting","one-way","one way","directional")):
                    warnings.append({"code":"one_way_path_requires_direction","sheet":sheet,"item":item,"state":state})
                    continue
                groups=definitions[state]
                if not isinstance(groups,list):
                    raise ValueError("Expected a list of internal port groups")
                for group in groups:
                    if not isinstance(group,list) or any(not isinstance(p,str) for p in group):
                        raise ValueError("Invalid internal port group")
                    compatible=[(sheet,item,p) for p in dict.fromkeys(group)
                                if data["ports"].get((sheet,item,p))==medium and usable((sheet,item,p))]
                    for a,b in combinations(compatible,2):
                        add(a,b,"internal",sheet=sheet,item=item,state=state)
    for link in project["links"]:
        a,b=node(link["out"]),node(link["in"])
        if index[a[0]]["ports"][a]==medium:
            add(a,b,"offpage",id=link["id"],direction_evidence="reviewed OUT/IN labels")
    return adjacency,warnings


def find_route(project, start, end, medium, matrix=None, selected=None):
    """Return one shortest structural path; do not claim unique or actual flow."""
    if not isinstance(medium,str) or not medium:
        raise ValueError("Specify a physical medium")
    if selected and matrix is None:
        raise ValueError("Step selections require an activation matrix")
    state,warnings=selections(project,matrix,selected or []) if matrix is not None else ({},[])
    adjacency,graph_warnings=graph(project,medium,state)
    a,b=node(start),node(end)
    if a==b:
        raise ValueError("Select distinct start and end ports")
    if a not in adjacency or b not in adjacency:
        raise ValueError("Unknown or incompatible start/end port")
    q=deque([a]); prev={a:None}
    while q and b not in prev:
        here=q.popleft()
        for there,edge in adjacency[here]:
            if there not in prev:
                prev[there]=(here,edge)
                q.append(there)
    path=[]
    if b in prev:
        here=b
        while prev[here] is not None:
            before,edge=prev[here]
            path.append({"from":endpoint(*before),"to":endpoint(*here),**edge})
            here=before
        path.reverse()
    return {"status":"draft","found":b in prev,"medium":medium,
            "mode":"expected_step_connectivity" if selected else "structural_connectivity",
            "start":start,"end":end,"path":path,"selected_steps":selected or [],
            "active_objects":[{"sheet":s,"item":i,**v} for (s,i),v in state.items() if v["active"]],
            "warnings":warnings+graph_warnings,
            "limitations":"Connectivity only; not a unique route, actual flow, hydraulic calculation or process safety approval."}
