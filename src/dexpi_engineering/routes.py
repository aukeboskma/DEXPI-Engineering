"""Conservative structural connectivity and expected port-state route queries.

Piping endpoint order is not reliable physical direction. This graph establishes
connectivity only, not pressure, flow, sterility, hydraulic capacity or safety.
"""
from collections import defaultdict
import networkx as nx

from .project import validate, sheet_index, endpoint, node
from .activation import selections
from .eventlog import emit, traced


def graph(project, medium, states=None):
    return _graph(project, {medium}, states)


def _graph(project, media, states=None):
    """Build a port graph with no unreviewed cross-sheet edges or inferred internal paths."""
    validate(project)
    index=sheet_index(project)
    adjacency=defaultdict(list)
    warnings=[]
    states=states or {}
    if not media or "signal" in media:
        raise ValueError("Signal connections are not process routes")

    def add(a,b,kind,**meta):
        entry={"kind":kind,**meta}
        adjacency[a].append((b,entry))
        adjacency[b].append((a,entry))

    for sheet,data in index.items():
        # Keep all declared compatible ports visible, including isolated ports.
        for n,m in data["ports"].items():
            if m in media:
                adjacency[n]
        def usable(n, medium):
            if n[1].startswith("J:"):
                return {r[2] for r in data["incidence"][n]}=={medium}
            if n[1].startswith("OPEN:"):
                return False
            # A shared named port is ambiguous: do not use it as an implicit junction.
            return data["ports"].get(n)==medium and len([r for r in data["incidence"][n] if r[2]!="signal"])<=1
        for eid,e in data["edges"].items():
            medium=e["svc"]
            if medium not in media:
                continue
            a,b=((sheet,e[s]["item"],e[s]["port"]) for s in ("from","to"))
            if usable(a,medium) and usable(b,medium):
                add(a,b,"pipe",sheet=sheet,id=eid,direction_evidence=e.get("dir"))
        shell=project["sheets"][sheet]["context"]["port_state_model"]
        for item,spec in shell["items"].items():
            definitions=spec.get("standen") or {}
            permanent=[k for k in ("always","altijd") if k in definitions]
            selected=states.get((sheet,item))
            names=list(permanent)
            if any(k not in permanent for k in definitions) and any(p["medium"] in media for p in spec["poorten"]) and not (selected and not selected["conditional"] and selected.get("state") is not None):
                warnings.append({"code":"unknown_port_state","sheet":sheet,"item":item})
            if selected and not selected["conditional"] and selected.get("state") is not None:
                names.append(selected["state"])
            groups_graph=nx.Graph()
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
                                if data["ports"].get((sheet,item,p)) in media and usable((sheet,item,p),data["ports"][(sheet,item,p)])]
                    if len(compatible)>1:
                        groups_graph.add_nodes_from(compatible)
                        groups_graph.add_edges_from((compatible[0],p) for p in compatible[1:])
            # A common chamber is a star, not a clique. A clique would create
            # fictitious alternate paths/cycles through unused ports of one valve.
            for component in nx.connected_components(groups_graph):
                ps=sorted(component)
                group=("internal_group",sheet,item,tuple(n[2] for n in ps))
                for n in ps:
                    add(n,group,"internal",sheet=sheet,item=item,states=list(dict.fromkeys(names)))
    for link in project["links"]:
        a,b=node(link["out"]),node(link["in"])
        if index[a[0]]["ports"][a] in media:
            add(a,b,"offpage",id=link["id"],direction_evidence="reviewed OUT/IN labels")
    return adjacency,warnings


def _edge_rows(adjacency):
    """Subdivide every edge; preserves distinct parallel physical pipes in a simple graph."""
    g=nx.Graph()
    g.add_nodes_from(adjacency)
    records={}
    seen=set()
    for a,neighbors in adjacency.items():
        for b,edge in neighbors:
            marker=id(edge)
            if marker in seen:
                continue
            seen.add(marker)
            # A self-loop cannot lie on a simple start-to-destination path.
            if a==b:
                continue
            token=("edge",len(records))
            records[token]=(a,b,edge)
            g.add_edge(a,token)
            g.add_edge(token,b)
    return g,records


def _corridor(g,a,b):
    """Exact union of simple s-t paths via the undirected block-cut tree.

    The blocks along the unique block-tree path contain exactly the graph
    edges that participate in at least one simple a-b path. A ring attached
    at only one articulation point is deliberately excluded.
    """
    if not nx.has_path(g,a,b):
        return nx.Graph()
    blocks=list(nx.biconnected_component_edges(g))
    tree=nx.Graph()
    for i,edges in enumerate(blocks):
        block=("block",i)
        vertices={v for edge in edges for v in edge}
        tree.add_edges_from((block,v) for v in vertices)
    selected={n[1] for n in nx.shortest_path(tree,a,b) if len(n)==2 and n[0]=="block"}
    corridor=nx.Graph()
    for i in selected:
        corridor.add_edges_from(blocks[i])
    return corridor


def _path_rows(path,records):
    """Collapse virtual chamber nodes back to a real port-to-port transition."""
    result=[]
    i=0
    while i<len(path)-1:
        a,token,b=path[i:i+3]
        edge=records[token][2]
        if len(b)==4:
            # Physical port -> common chamber -> physical port.
            other=path[i+4]
            result.append({"from":endpoint(*a),"to":endpoint(*other),**edge})
            i+=4
        else:
            result.append({"from":endpoint(*a),"to":endpoint(*b),**edge})
            i+=2
    return result


def _paths(corridor,a,b,limit,budget):
    """Bound route enumeration, never the exact corridor coverage."""
    paths=[]
    stack=[iter(corridor[a])]
    path=[a]
    visited={a}
    expansions=0
    while stack:
        try:
            n=next(stack[-1])
        except StopIteration:
            stack.pop()
            visited.remove(path.pop())
            continue
        expansions+=1
        if expansions>budget:
            return paths,False
        if n in visited:
            continue
        if n==b:
            if len(paths)>=limit:
                return paths,False
            paths.append(path+[b])
            continue
        path.append(n)
        visited.add(n)
        stack.append(iter(corridor[n]))
    return paths,True


def edge_ref(edge):
    if edge["kind"]=="pipe":
        return {"kind":"pipe","sheet":edge["sheet"],"id":edge["id"]}
    if edge["kind"]=="offpage":
        return {"kind":"offpage","id":edge["id"]}
    raise ValueError("Expected a pipe or reviewed off-page reference")


def _physical_rows(tokens,records):
    rows=[]
    for token in sorted(tokens,key=lambda t:t[1]):
        a,b,meta=records[token]
        if meta["kind"] in ("pipe","offpage"):
            rows.append({"from":endpoint(*a),"to":endpoint(*b),**meta})
    return rows


@traced("route_analysis")
def find_route(project, start, end, medium, matrix=None, selected=None, *, max_routes=32, search_budget=100000, observed_states=None, end_medium=None):
    """Compute full structural corridor and a bounded list of simple routes.

    The legacy path field remains the shortest representative route. Coverage
    is exact even when the list of individual routes is truncated.
    """
    if not isinstance(medium,str) or not medium:
        raise ValueError("Specify a physical medium")
    if type(max_routes) is not int or not 1<=max_routes<=200 or type(search_budget) is not int or not 1<=search_budget<=1000000:
        raise ValueError("Invalid route enumeration limits")
    if selected and matrix is None:
        raise ValueError("Step selections require an activation matrix")
    if observed_states is not None and (matrix is not None or selected):
        raise ValueError("Observed feedback states cannot be combined with expected states")
    state,warnings=selections(project,matrix,selected or []) if matrix is not None else (observed_states or {},[])
    a,b=node(start),node(end)
    if end_medium is not None:
        if not isinstance(end_medium,str) or not end_medium or "unknown" in (medium,end_medium):
            raise ValueError("Select known physical media")
        index=sheet_index(project)
        for port,expected in ((a,medium),(b,end_medium)):
            if index.get(port[0],{}).get("ports",{}).get(port)!=expected:
                raise ValueError("Endpoint medium mismatch")
    adjacency,graph_warnings=_graph(project,{medium,end_medium or medium},state)
    if a==b:
        raise ValueError("Select distinct start and end ports")
    if a not in adjacency or b not in adjacency:
        raise ValueError("Unknown or incompatible start/end port")
    g,records=_edge_rows(adjacency)
    corridor=_corridor(g,a,b)
    found=a in corridor
    routes=[]
    complete=True
    shortest=[]
    if found:
        shortest=_path_rows(nx.shortest_path(corridor,a,b),records)
        paths,complete=_paths(corridor,a,b,max_routes,search_budget)
        routes=[_path_rows(p,records) for p in paths]
        if not routes:
            routes=[shortest]
            complete=False
    def in_graph(h,token):
        x,y,_=records[token]
        return h.has_edge(x,token) and h.has_edge(token,y)
    on_route={token for token in records if in_graph(corridor,token)}
    reachable=nx.node_connected_component(g,a)
    outside={token for token in records if token in reachable and token not in on_route}
    groups=defaultdict(set)
    for token in on_route:
        x,y,meta=records[token]
        if meta["kind"]=="internal":
            port,group=(x,y) if len(x)==3 else (y,x)
            groups[group].add(port[2])
    internal_groups=[{"sheet":g[1],"item":g[2],"ports":sorted(ps)} for g,ps in sorted(groups.items())]
    branch_points=[{"sheet":n[0],"item":n[1],"port":n[2],"degree":corridor.degree(n)}
                   for n in corridor if len(n)==3 and corridor.degree(n)>2]
    cycle_rank=corridor.number_of_edges()-corridor.number_of_nodes()+1 if found else 0
    reachable_graph=g.subgraph(reachable)
    reachable_cycle_rank=reachable_graph.number_of_edges()-reachable_graph.number_of_nodes()+1
    emit("route_analyzed","INFO" if found else "WARNING",found=found,routes=len(routes),coverage_complete=True,findings=len(warnings)+len(graph_warnings))
    return {"status":"draft","found":found,"medium":medium,
            **({"end_medium":end_medium} if end_medium else {}),
            "mode":"feedback_indicated_connectivity" if observed_states is not None else "expected_step_connectivity" if selected else "structural_connectivity",
            "start":start,"end":end,"path":shortest,"routes":routes,
            "route_edges":_physical_rows(on_route,records),"route_internal_groups":internal_groups,
            "corridor_branch_points":branch_points,
            "reachable_outside_route":_physical_rows(outside,records),
            "coverage_complete":True,"route_list_complete":complete,
            "route_count":len(routes) if complete else None,"routes_listed":len(routes),
            "has_alternatives":cycle_rank>0,"corridor_cycle_rank":cycle_rank,
            "reachable_cycle_rank":reachable_cycle_rank,"selected_steps":selected or [],
            "active_objects":[{"sheet":s,"item":i,**v} for (s,i),v in state.items() if v["active"] and not v["conditional"]],
            "conditional_assignments":[{"sheet":s,"item":i,**v} for (s,i),v in state.items() if v["conditional"]],
            "warnings":warnings+graph_warnings,
            "limitations":"Undirected expected connectivity, not actual flow, direction, hydraulic calculation or process safety approval."}
