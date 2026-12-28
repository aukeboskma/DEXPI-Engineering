"""Optional, conservative association of standalone DXF labels with draft objects."""
from collections import Counter, defaultdict
from math import dist, isfinite
import re

from ezdxf import bbox


def validate(config, blocks):
    if not isinstance(config, list):
        raise ValueError("text_tag_rules must be a list")
    known = {name.casefold(): rule for name,rule in blocks.items()}
    configured = set()
    for rule in config:
        if not isinstance(rule,dict):
            raise ValueError("Invalid text tag rule")
        for field in ("blocks","prefixes","layers"):
            values = rule.get(field)
            if not isinstance(values,list) or not values or not all(isinstance(s,str) and s.strip() for s in values):
                raise ValueError(f"Expected nonempty text tag {field}")
        for name in rule["blocks"]:
            if name.casefold() in configured:
                raise ValueError("A block can only have one text tag rule")
            configured.add(name.casefold())
            block = known.get(name.casefold())
            if not block or "Connector" in block["class"]:
                raise ValueError("Unknown block or connector in text tag rule")
        for field in ("max_distance","margin"):
            value = rule.get(field)
            if type(value) not in (int,float) or not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid text tag {field}")


def associate(doc, result, config, issue):
    """Require the same mutual nearest pair at both anchor and visual center."""
    def canonical(tag):
        return tag.upper().replace("-","")

    labels = result["text_candidates"]
    counts = Counter(canonical(t["text"]) for t in labels)
    counts.update(canonical(s) for o in result["objects"] for s in o["tag_candidates"])
    objects = {o["handle"]:o for o in result["objects"]}
    scores = defaultdict(dict)
    reverse = defaultdict(dict)
    limits = {}
    centers = {}
    radius = max(r["max_distance"]+r["margin"] for r in config)
    families = {o["block"].casefold():o["category"] if o["category"]=="component"
                else o["dexpi_class"] for o in objects.values()}
    for rule in config:
        names = {name.casefold() for name in rule["blocks"]}
        competitors = {families.get(name) for name in names}
        layers = {name.casefold() for name in rule["layers"]}
        prefixes = {s.upper() for s in rule["prefixes"]}
        for t in labels:
            match = re.fullmatch(r"([A-Z]+)[0-9]{2,12}",canonical(t["text"]))
            if not match or match[1] not in prefixes or t["layer"].casefold() not in layers:
                continue
            k = t["handle"]
            if k not in centers:
                entity = doc.entitydb[k]
                anchor = (entity.ocs().to_wcs(entity.get_placement()[1])
                          if entity.dxftype()=="TEXT" else entity.dxf.insert)
                box = bbox.extents([entity])
                if not box.has_data or abs(anchor.z)>1e-8:
                    continue
                centers[k] = (tuple(anchor)[:2],tuple(box.center)[:2])
            for h,o in objects.items():
                if families[o["block"].casefold()] not in competitors:
                    continue
                pair = tuple(dist(o["position"],p) for p in centers[k])
                if min(pair)>radius:
                    continue
                scores[h][k] = reverse[k][h] = pair
                if o["block"].casefold() in names:
                    limits[h,k] = rule

    def separated(options,key,margin):
        return all(all(a+margin<=b for a,b in zip(options[key],other))
                   for candidate,other in options.items() if candidate!=key)

    for t in labels:
        k = t["handle"]
        if counts[canonical(t["text"])] != 1:
            continue
        for h,pair in reverse[k].items():
            if (h,k) not in limits:
                continue
            o,rule = objects[h],limits[h,k]
            if o["tag_candidates"] or o["tag"] or max(pair)>rule["max_distance"]:
                continue
            if separated(scores[h],k,rule["margin"]) and separated(reverse[k],h,rule["margin"]):
                o["tag"] = t["text"]
                o["tag_source"] = {"handle":k,"method":"mutual_text","distances":list(pair)}
                t["object_id"] = o["id"]
                issue("review_text_tag",[h,k],"Check inferred tag against the drawing")
