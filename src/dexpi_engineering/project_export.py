"""Combine independent conceptual models and verify native numbered references.

DEXPI 2.0.1 supports off-page pipe connector references by number/drawing.
This exporter does not invent a drawn line between drawings or merge equipment
with the same tag. The project sidecar retains authoritative review provenance.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from .project import validate, sheet_index, key
from .topology_adapter import bridge, verify_roundtrip


def export_project(project,out):
    from pydexpi.pydexpi_classes import pydexpi_classes as c
    from pydexpi.toolkits.model_toolkit import get_all_instances_in_model
    out=Path(out)
    if out.exists():
        raise ValueError("Output directory already exists")
    report=validate(project)
    index=sheet_index(project)
    scope=report["sha256"][:24]
    plant=c.PlantModel(id="project_plant_"+scope)
    model=c.EngineeringModel(id="project_model_"+scope,conceptualModel=plant,originatingSystemName="DEXPI Engineering project (draft)")
    ledger={"schema_version":1,"status":"draft","objects":{},"ports":[],"connections":[],"findings":[],
            "excluded":[],"reviewed_offpage_references":[],"summary":{"physical_connections":0},
            "project_validation":report}
    by_sheet={}
    for sheet,r in project["sheets"].items():
        context=r["context"]
        source,local=bridge(context["model"],context["port_state_model"],context["source_id"])
        by_sheet[sheet]=(local,{i.id:i for i in get_all_instances_in_model(source)})
        for attr in ("taggedPlantItems","processInstrumentationFunctions","pipingNetworkSystems"):
            getattr(plant,attr).extend(getattr(source.conceptualModel,attr))
        for item,record in local["objects"].items():
            ledger["objects"][json.dumps([sheet,item],ensure_ascii=False)]={"sheet":sheet,"item":item,**record}
        for field in ("ports","connections","findings","excluded"):
            ledger[field].extend({"sheet":sheet,**v} for v in local[field])
        ledger["summary"]["physical_connections"]+=local["summary"]["physical_connections"]
    tags=Counter(key(r["tag"]).replace("-","") for r in ledger["objects"].values() if r.get("tag"))
    if any(n>1 for n in tags.values()):
        raise ValueError("Combined DEXPI export refuses duplicate normalized tags; review duplicate asset identity first")
    connector_codes={s:Counter(key(c["code"]) for c in d["connectors"].values() if key(c["code"])) for s,d in index.items()}
    for link in project["links"]:
        for side,opposite in (("out","in"),("in","out")):
            own,target=link[side],link[opposite]
            target_c=index[target["sheet"]]["connectors"][(target["sheet"],target["item"])]
            own_c=index[own["sheet"]]["connectors"][(own["sheet"],own["item"])]
            number=target_c["code"]
            if not isinstance(number,str) or not number.strip() or connector_codes[target["sheet"]][key(number)]!=1:
                raise ValueError("Native connector reference requires a unique nonempty target connector number on its drawing")
            if not isinstance(own_c["code"],str) or not own_c["code"].strip():
                raise ValueError("Native connector reference requires a nonempty source connector number")
            own_ledger,instances=by_sheet[own["sheet"]]
            oid=own_ledger["objects"][own["item"]]["dexpi_id"]
            refid="opc_ref_"+sha256((scope+"\0"+link["id"]+"\0"+side).encode()).hexdigest()[:26]
            instances[oid].connectorReference=c.PipeOffPageConnectorReferenceByNumber(id=refid,
                  referencedConnectorNumber=number,referencedDrawingNumber=target["sheet"])
            ledger["reviewed_offpage_references"].append({"link":link["id"],"source":own,"target":target,
                "source_dexpi_id":oid,"reference_id":refid,"target_number":number,"target_drawing":target["sheet"]})
    xml,loaded=verify_roundtrip(model,ledger)
    for r in ledger["reviewed_offpage_references"]:
        actual=loaded[r["source_dexpi_id"]].connectorReference
        if (not isinstance(actual,c.PipeOffPageConnectorReferenceByNumber) or actual.id!=r["reference_id"] or
                actual.referencedConnectorNumber!=r["target_number"] or actual.referencedDrawingNumber!=r["target_drawing"]):
            raise ValueError("DEXPI strict roundtrip lost a reviewed off-page reference")
    ledger["roundtrip"]["offpage_references_checked"]=len(ledger["reviewed_offpage_references"])
    out.mkdir(parents=True,exist_ok=False)
    (out/"draft-project.xml").write_text(xml,encoding="utf-8")
    (out/"translation-ledger.json").write_text(json.dumps(ledger,indent=2,ensure_ascii=False),encoding="utf-8")
    (out/"project.json").write_text(json.dumps(project,indent=2,ensure_ascii=False),encoding="utf-8")
    return ledger
