"""Optional DEXPI 2.0.1 inventory adapter. Intentionally omits topology."""
from pathlib import Path


def export_inventory(result, target):
    """Export a reviewed candidate inventory, not a complete P&ID.

    Refuse missing/duplicate tags and other blocking findings. Valve components
    are placed in separate unconnected segments, never a fictional pipe route.
    """
    if result["summary"]["blocking_findings"] or not result["objects"]:
        raise ValueError("DEXPI inventory refused: blocking findings or no recognized objects")
    if any(o["category"] == "connector" for o in result["objects"]):
        raise ValueError("Off-page connectors require project topology export; inventory-only export is not supported")
    from pydexpi.pydexpi_classes import pydexpi_classes as c
    from pydexpi.loaders.xml_serializer import DexpiXmlSerializer
    from pydexpi.loaders.public import load_xml_with_report

    scope = result["source"]["sha256"][:24]
    plant = c.PlantModel(id=f"draft_{scope}_plant")
    for obj in result["objects"]:
        oid = f"dxf_{scope}_{obj['handle']}"
        cls = getattr(c, obj["dexpi_class"])
        if obj["category"] == "equipment":
            nozzles = [c.Nozzle(id=f"{oid}_nozzle_{i}", subTagName=p["name"],
                                 nodes=[c.PipingNode(id=f"{oid}_node_{i}")])
                       for i, p in enumerate(obj["ports"])]
            plant.taggedPlantItems.append(cls(id=oid, tagName=obj["tag"], nozzles=nozzles))
        elif obj["category"] == "instrument":
            plant.processInstrumentationFunctions.append(cls(id=oid, processInstrumentationFunctionNumber=obj["tag"]))
        elif obj["category"] == "component":
            nodes = [c.PipingNode(id=f"{oid}_node_{i}") for i in range(len(obj["ports"]))]
            item = cls(id=oid, pipingComponentName=obj["tag"], nodes=nodes)
            segment = c.PipingNetworkSegment(id=f"{oid}_segment", items=[item], sourceItem=item, targetItem=item)
            plant.pipingNetworkSystems.append(c.PipingNetworkSystem(id=f"{oid}_system", segments=[segment]))
        else:
            raise ValueError(f"Unknown category: {obj['category']}")
    model = c.EngineeringModel(id=f"draft_{scope}_engineering", conceptualModel=plant, originatingSystemName="DEXPI Engineering P&ID converter (draft inventory)")
    xml = DexpiXmlSerializer().export_to_string(model)
    target = Path(target)
    target.write_text(xml, encoding="utf-8")
    loaded = load_xml_with_report(xml, strict=True)
    if loaded.errors:
        raise ValueError(f"DEXPI strict reload reported {len(loaded.errors)} issues")
    p = loaded.model.conceptualModel
    expected = {(o["id"].replace("o:", "dxf_", 1), o["tag"], o["dexpi_class"]) for o in result["objects"]}
    # The serializer may canonicalise IDs, so check by tag/class and total count.
    observed = [(o.tagName, type(o).__name__) for o in p.taggedPlantItems]
    observed += [(o.processInstrumentationFunctionNumber, type(o).__name__) for o in p.processInstrumentationFunctions]
    observed += [(o.pipingComponentName, type(o).__name__)
                 for sys in p.pipingNetworkSystems for seg in sys.segments for o in seg.items]
    if len(observed) != len(expected) or set(observed) != {(tag, cls) for _, tag, cls in expected}:
        raise ValueError("DEXPI inventory did not survive strict round-trip")

    from pydexpi.validation import validate, LevelOfRecommendation
    issues = validate(loaded.model)
    mandatory = [i for i in issues if i.level_of_recommendation == LevelOfRecommendation.MANDATORY]
    if mandatory:
        raise ValueError(f"DEXPI mandatory validation: {len(mandatory)} issues: " + "; ".join(i.short_description for i in mandatory))
    return [{"level": str(i.level_of_recommendation), "rule": i.applied_rule_id,
             "detail": i.short_description} for i in issues]
