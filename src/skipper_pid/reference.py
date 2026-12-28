"""Compare recognized tag/class pairs to an independently supplied DEXPI model."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from .extract import TAG


def compare_reference(result, path):
    from pydexpi.loaders.public import load_xml_with_report
    from pydexpi.pydexpi_classes import pydexpi_classes as c
    from pydexpi.toolkits.model_toolkit import get_all_instances_in_model
    path = Path(path)
    if path.suffix.lower() != ".xml" or path.stat().st_size > 100*1024*1024:
        raise ValueError("Reference must be XML of at most 100 MiB")
    raw = path.read_bytes()
    loaded = load_xml_with_report(raw, strict=True)
    if loaded.errors:
        raise ValueError(f"Reference loader reported {len(loaded.errors)} issues; no comparison performed")
    if not isinstance(loaded.model.conceptualModel, c.PlantModel):
        raise ValueError("Reference is not a DEXPI plant model")
    actual, expected = defaultdict(list), defaultdict(list)
    def key(tag):
        return tag.upper().replace("-", "")
    for o in result["objects"]:
        if o["tag"]:
            actual[key(o["tag"])].append(o["dexpi_class"])
    types = (c.ProcessEquipment, c.PipingComponent, c.ProcessInstrumentationFunction)
    skipped = 0
    for o in get_all_instances_in_model(loaded.model, types):
        if isinstance(o, c.ProcessInstrumentationFunction):
            tag = o.processInstrumentationFunctionNumber
        elif isinstance(o, c.PipingComponent):
            tag = o.pipingComponentName
        else:
            tag = o.tagName
        if not isinstance(tag, str) or not TAG.fullmatch(tag.strip()):
            skipped += 1
            continue
        expected[key(tag.strip())].append(type(o).__name__)
    if not expected:
        raise ValueError("Reference contains no supported tagged objects; comparison refused")
    rows = []
    for tag in sorted(actual.keys() | expected.keys()):
        a, b = sorted(actual[tag]), sorted(expected[tag])
        status = ("duplicate" if max(len(a),len(b)) > 1 else "missing_from_dxf" if not a else
                  "extra_in_dxf" if not b else "match" if a == b else "class_difference")
        rows.append({"tag_key":tag,"dxf_classes":a,"reference_classes":b,"status":status})
    return {"filename":path.name,"sha256":sha256(raw).hexdigest(),
            "scope":"tag_class_only", "skipped_reference_objects":skipped, "rows":rows}
