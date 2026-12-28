"""Bridge a supplied port-level JSON model to a draft DEXPI 2.0.1 model.

Structural source/target order is retained, not an assertion of flow. No PLC
operation is performed. The context sidecar is authoritative for information
which this DEXPI representation cannot express yet.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from .extract import TAG

EQUIPMENT = {
    "tank": "Tank", "vessel": "Vessel", "centrifugal_pump": "CentrifugalPump",
    "heat_exchanger": "HeatExchanger", "heater": "Heater",
    "centrifuge": "Centrifuge", "agitator": "Agitator",
}
COMPONENT = {
    "on_off_valve": "OperatedValve", "manual_valve": "OperatedValve",
    "butterfly_valve": "ButterflyValve", "check_valve": "CheckValve",
    "control_valve": "OperatedValve", "needle_valve": "NeedleValve",
    "solenoid_valve": "OperatedValve", "pressure_regulator": "OperatedValve",
    "steam_trap": "SteamTrap", "strainer": "Strainer", "flexible_hose": "Hose",
    "tee": "PipeTee",
}


def read_json(path):
    path = Path(path)
    if path.stat().st_size > 100 * 1024 * 1024:
        raise ValueError(f"{path.name}: file exceeds 100 MiB")
    return json.loads(path.read_text(encoding="utf-8"))


def bridge(model, shell, source_id):
    """Return a DEXPI EngineeringModel and explicit translation ledger."""
    from pydexpi.pydexpi_classes import pydexpi_classes as c
    items, ports, edges = model["items"], shell["items"], model["conns"]
    if str(model["sheet"]) != str(shell["tekening"]) or set(items) != set(ports):
        raise ValueError("Model/shell item sets or drawing numbers do not match")
    if set(items) & set(model["instruments"]):
        raise ValueError("Equipment/component and instrument IDs overlap")
    shell_edges = {e["id"]: e for e in shell["verbindingen"]}
    if len(shell_edges) != len(shell["verbindingen"]) or len({e["id"] for e in edges}) != len(edges) or set(shell_edges) != {e["id"] for e in edges}:
        raise ValueError("Model/shell connection IDs do not match or are duplicated")
    for e in edges:
        q = shell_edges[e["id"]]
        if (e["from"],e["to"],e["svc"],e["dir"]) != (q["van"],q["naar"],q["medium"],q["richting"]):
            raise ValueError(f"Model/shell connection mismatch: {e['id']}")
    scope = sha256((source_id+"\0"+str(model["sheet"])).encode()).hexdigest()[:20]
    def uid(kind, original):
        return f"{kind}_{scope}_{sha256(original.encode()).hexdigest()[:24]}"
    plant = c.PlantModel(id=uid("plant",str(model["sheet"])))
    m = c.EngineeringModel(id=uid("draft",str(model["sheet"])), conceptualModel=plant,
                           originatingSystemName="DEXPI Engineering P&ID bridge (draft)")
    ledger = {"schema_version": 1, "status": "draft", "objects": {}, "ports": [],
              "connections": [], "findings": [], "excluded": []}
    findings = ledger["findings"]
    holders = {}
    normalized_tags = defaultdict(list)
    for i, orig in items.items():
        if isinstance(orig.get("tag"), str) and orig["tag"]:
            normalized_tags[orig["tag"].upper().replace("-","")].append(i)
    for i in model["instruments"]:
        if TAG.fullmatch(i):
            normalized_tags[i.upper().replace("-","")].append(i)
    duplicates={k:v for k,v in normalized_tags.items() if len(v)>1}
    if duplicates:
        raise ValueError(f"Duplicate normalized tags: {duplicates}")
    created = {}
    singleton_items = {}
    directional = {}
    incidence = defaultdict(list)
    for e in edges:
        if e["svc"] == "signal":
            continue
        for side in ("from","to"):
            incidence[e[side]["item"]].append((e, side))
    def add_system(key, **kw):
        segment = c.PipingNetworkSegment(id=uid("segment",key), **kw)
        plant.pipingNetworkSystems.append(c.PipingNetworkSystem(id=uid("system",key), segments=[segment]))
    def retain_item(i, obj, cls, tag):
        created[i] = obj
        ledger["objects"][i] = {"dexpi_id":obj.id,"class":cls,"tag":tag}
    for i, orig in items.items():
        spec = ports[i]
        ps = [p for p in spec["poorten"] if p["medium"] != "signal"]
        pn = [p["naam"] for p in ps]
        if len(pn) != len(set(pn)):
            raise ValueError(f"Duplicate port names on {i}")
        tag = orig.get("tag")
        if tag is not None and not isinstance(tag, str):
            raise ValueError(f"Invalid tag for {i}")
        if tag and not TAG.fullmatch(tag):
            findings.append({"code":"nonstandard_tag","item":i,"tag":tag})
        kind = orig["kind"]
        category = orig["cat"]
        oid = uid("item",i)
        if category == "equipment":
            cls = EQUIPMENT.get(kind,"ProcessEquipment")
            if kind=="heat_exchanger" and (spec.get("kanalen") or "platen" in str(orig.get("name","")).casefold()):
                cls="PlateHeatExchanger"
            if cls == "ProcessEquipment":
                findings.append({"code":"generic_equipment_class","item":i,"kind":kind})
            nozzles=[]
            for p in ps:
                k=p["naam"]
                node = c.PipingNode(id=uid("node",i+"\0"+k))
                nozzle = c.Nozzle(id=uid("nozzle",i+"\0"+k), subTagName=k, nodes=[node])
                nozzles.append(nozzle)
                holders[i,k]=(nozzle,node)
            obj = getattr(c,cls)(id=oid,tagName=tag,nozzles=nozzles)
            plant.taggedPlantItems.append(obj)
        elif category == "component":
            cls = COMPONENT.get(kind, "PipeFitting")
            if kind not in COMPONENT:
                findings.append({"code":"generic_component_class","item":i,"kind":kind})
            obj = getattr(c,cls)(id=oid,pipingComponentName=tag,
                nodes=[c.PipingNode(id=uid("node",i+"\0"+k)) for k in pn])
            for k,n in zip(pn,obj.nodes,strict=True):
                holders[i,k]=(obj,n)
            singleton_items[i]=obj
        elif category == "connector":
            d=(orig.get("opc") or {}).get("direction")
            wants="from" if d=="in" else "to" if d=="out" else None
            if wants is None or len(incidence[i]) != 1 or incidence[i][0][1] != wants or not pn:
                ledger["excluded"].append({"item":i,"reason":"connector direction/connection unresolved; retained in sidecar"})
                continue
            cls="FlowInPipeOffPageConnector" if d=="in" else "FlowOutPipeOffPageConnector"
            opc=orig.get("opc") or {}
            obj=getattr(c,cls)(id=oid,pipeConnectorNumber=opc.get("code"),
                nodes=[c.PipingNode(id=uid("node",i+"\0"+k)) for k in pn])
            # DEXPI connector reference is deliberately not set: opposite drawing
            # identity/number was not independently verified.
            directional[i]=obj
            for k,n in zip(pn,obj.nodes,strict=True):
                holders[i,k]=(obj,n)
        else:
            raise ValueError(f"Unexpected category {category} for {i}")
        retain_item(i,obj,cls,tag)
        for k in pn:
            owner,node=holders[i,k]
            ledger["ports"].append({"item":i,"port":k,"owner_id":owner.id,"node_id":node.id})
    for i, inst in model["instruments"].items():
        tag=i if TAG.fullmatch(i) else None
        cls="ProcessInstrumentationFunction"
        loc={"field":c.LocationClassification.FIELD,"panel":c.LocationClassification.CONTROLPANEL}.get(inst.get("location"))
        obj=c.ProcessInstrumentationFunction(id=uid("instrument",i),processInstrumentationFunctionNumber=tag,location=loc)
        plant.processInstrumentationFunctions.append(obj)
        retain_item(i,obj,cls,tag)
        # Measurements and PLC bindings can be geometry-inferred; stay in sidecar.
    for i, refs in sorted(incidence.items()):
        if not i.startswith("J:"):
            continue
        cls="PipeTee" if len(refs)==3 else "PipeFitting"
        obj=getattr(c,cls)(id=uid("junction",i),nodes=[
            c.PipingNode(id=uid("junction_node",i+"\0"+e["id"]+"\0"+side)) for e,side in refs])
        retain_item(i,obj,cls,None)
        for (e,side),n in zip(refs,obj.nodes,strict=True):
            holders[i,e["id"]+"\0"+side]=(obj,n)
            ledger["ports"].append({"item":i,"connection":e["id"],"side":side,"owner_id":obj.id,"node_id":n.id})
        singleton_items[i]=obj
    for i, obj in singleton_items.items():
        add_system("item:"+i,items=[obj],sourceItem=obj,targetItem=obj)
    used=Counter()
    for e in edges:
        if e["svc"]=="signal":
            ledger["connections"].append({"id":e["id"],"status":"sidecar_only_signal"})
            continue
        mapped=[]
        row={"id":e["id"],"status":"mapped","direction_evidence":e.get("dir"),"endpoints":{}}
        composed=[]
        for side in ("from","to"):
            end=e[side]
            i,k=end["item"],end["port"]
            key=(i,e["id"]+"\0"+side) if i.startswith("J:") else (i,k)
            holder=holders.get(key)
            if holder is None:
                row["status"]="partial_open"
                row["endpoints"][side]={"original":end,"owner_id":None,"node_id":None}
                mapped.append((None,None))
                findings.append({"code":"unmapped_physical_endpoint","connection":e["id"],"side":side,"endpoint":end})
            else:
                owner,node=holder
                mapped.append(holder)
                used[node.id]+=1
                row["endpoints"][side]={"original":end,"owner_id":owner.id,"node_id":node.id}
                if i in directional:
                    composed.append(directional[i])
        (a,an),(b,bn)=mapped
        pipe=c.Pipe(id=uid("pipe",e["id"]),sourceItem=a,sourceNode=an,targetItem=b,targetNode=bn)
        # Each explicit edge is exported as its own segment (not inferred
        # plant line-number grouping). Shared item/node references retain topology.
        add_system("edge:"+e["id"],items=composed,connections=[pipe],
                   sourceItem=a,sourceNode=an,targetItem=b,targetNode=bn,fluidCode=e["svc"])
        row["dexpi_id"]=pipe.id
        ledger["connections"].append(row)
    for n,count in sorted(used.items()):
        if count>1:
            findings.append({"code":"shared_port_multiple_connections","node_id":n,"count":count})
    ledger["summary"]={"source_objects":len(items),"source_instruments":len(model["instruments"]),
        "mapped_items_including_junctions":len(created),
        "mapped_instruments":len(model["instruments"]),
        "source_connections":len(edges),"physical_connections":sum(e["svc"]!="signal" for e in edges),
        "mapped_full":sum(r["status"]=="mapped" for r in ledger["connections"]),
        "mapped_partial":sum(r["status"]=="partial_open" for r in ledger["connections"]),
        "signals_sidecar":sum(r["status"]=="sidecar_only_signal" for r in ledger["connections"]),
        "excluded_connectors":len(ledger["excluded"]),"explicit_junctions":sum(i.startswith("J:") for i in created)}
    return m,ledger


def verify_roundtrip(obj, ledger):
    """Verify exported XML identities, ports, pipe endpoints and mandatory rules."""
    from pydexpi.loaders.xml_serializer import DexpiXmlSerializer
    from pydexpi.loaders.public import load_xml_with_report
    from pydexpi.validation import validate,LevelOfRecommendation
    from pydexpi.toolkits.model_toolkit import get_all_instances_in_model
    from pydexpi.pydexpi_classes import pydexpi_classes as c
    xml=DexpiXmlSerializer().export_to_string(obj)
    loaded=load_xml_with_report(xml,strict=True)
    if loaded.errors:
        raise ValueError(f"Strict XML reload reported {len(loaded.errors)} issues")
    observations=validate(loaded.model)
    ledger["dexpi_validation"]=[{"level":str(i.level_of_recommendation),"rule":i.applied_rule_id,
        "message":i.short_description,"ids":i.affected_component_ids} for i in observations]
    mandatory=[i for i in observations if i.level_of_recommendation==LevelOfRecommendation.MANDATORY]
    if mandatory:
        raise ValueError("Mandatory DEXPI errors: "+"; ".join(i.short_description for i in mandatory[:12]))
    # Verify object identities/classes, plus every physical pipe endpoint/node.
    instances=get_all_instances_in_model(loaded.model)
    byid={i.id:i for i in instances}
    if len(byid)!=len(instances):
        raise ValueError("DEXPI roundtrip duplicate object IDs")
    for i,r in ledger["objects"].items():
        o=byid.get(r["dexpi_id"])
        if o is None or type(o).__name__!=r["class"]:
            raise ValueError(f"DEXPI roundtrip lost/changed object {i}")
        if r["tag"]:
            vals=[getattr(o,k,None) for k in ("tagName","pipingComponentName","processInstrumentationFunctionNumber")]
            if r["tag"] not in vals:
                raise ValueError(f"DEXPI roundtrip lost tag {i}")
    for p in ledger["ports"]:
        owner,node=byid.get(p["owner_id"]),byid.get(p["node_id"])
        if owner is None or node is None or not any(n is node for n in owner.nodes):
            raise ValueError(f"DEXPI roundtrip lost port {p}")
    for r in ledger["connections"]:
        if r["status"]=="sidecar_only_signal":
            continue
        p=byid.get(r["dexpi_id"])
        if not isinstance(p,c.Pipe):
            raise ValueError(f"DEXPI roundtrip lost connection {r['id']}")
        for side,a,b in (("from","sourceItem","sourceNode"),("to","targetItem","targetNode")):
            target=r["endpoints"][side]
            if (getattr(getattr(p,a),"id",None),getattr(getattr(p,b),"id",None))!=(target["owner_id"],target["node_id"]):
                raise ValueError(f"DEXPI endpoint mismatch {r['id']} {side}")
    count=sum(isinstance(i,c.Pipe) for i in instances)
    if count!=ledger["summary"]["physical_connections"]:
        raise ValueError("Unexpected DEXPI pipe count")
    ledger["roundtrip"]={"objects_checked":len(ledger["objects"]),"ports_checked":len(ledger["ports"]),
                         "pipes_checked":count,"mandatory_issues":len(mandatory),
                         "other_validation_issues":len(observations)-len(mandatory)}
    return xml, byid


def export_topology(model, shell, source_id, out, context=None):
    """Create XML+context+ledger. Fail closed on mandatory/roundtrip errors."""
    obj,ledger=bridge(model,shell,source_id)
    xml,_=verify_roundtrip(obj,ledger)
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    (out/"draft-topology.xml").write_text(xml,encoding="utf-8")
    (out/"translation-ledger.json").write_text(json.dumps(ledger,indent=2,ensure_ascii=False),encoding="utf-8")
    (out/"process-context.json").write_text(json.dumps({"schema_version":1,"status":"draft",
        "source_id":source_id,"model":model,"port_state_model":shell,
        "supplied_context":context or {}},indent=2,ensure_ascii=False),encoding="utf-8")
    return ledger
