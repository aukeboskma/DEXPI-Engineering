"""Exporteren: DEXPI 2.0.1 (gevalideerd), het volledige model als JSON, en lijsten als CSV."""
from __future__ import annotations

import collections
import csv
import datetime as dt
import json
import re
from pathlib import Path

from . import __version__
from . import soorten as S
from .bewerken import EINDSOORT, NODE, midden
from .project import Project

ZONDER_NAAM = {"other", "flexible_hose", "tee", "drain", "relief_valve", "steam_trap", "sample_point", "strainer", "sump", "agitator", "centrifuge"}


def strengen(p: Project, sheet: str) -> list[dict]:
    """leidingstukken tussen onderdelen, T-stukken en einden; tussenpunten zijn weggelaten"""
    tussen = lambda i: p.items[i]["type"] == "knoop" and len(p.aan[i]) == 2
    klaar, uit = set(), []
    for start in sorted(c["id"] for c in p.conns.values() if c["sheet"] == sheet):
        if start in klaar:
            continue
        klaar.add(start)
        c = p.conns[start]
        keten = [(start, 1)]
        kop = {"a": (c["a"], c["ap"]), "b": (c["b"], c["bp"])}
        for e, r in (("b", 1), ("a", -1)):
            i, cid, ri = kop[e][0], start, r
            while tussen(i):
                n = next(iter(p.aan[i] - {cid}), None)
                if n is None or n in klaar or p.conns[n]["medium"] != c["medium"]:
                    break
                d = p.conns[n]
                vooruit = d["a"] == i
                klaar.add(n)
                keten.append((n, 1 if vooruit == (e == "b") else -1))
                kop[e] = (d["b"], d["bp"]) if vooruit else (d["a"], d["ap"])
                i, cid = kop[e][0], n
        dirs = {p.conns[n]["dir"] * s if abs(p.conns[n]["dir"]) == 1 else p.conns[n]["dir"] for n, s in keten} - {0}
        d = dirs.pop() if len(dirs) == 1 else 0
        br = {p.conns[n]["dirbron"] for n, _ in keten}
        uit.append({"id": start, "stukken": [n for n, _ in keten], "van": kop["a"], "naar": kop["b"], "medium": c["medium"], "richting": d, "getekend": bool(br & {"pijl", "hand", "verwijzing"}),
                    "dn": next((p.conns[n]["dn"] for n, _ in keten if p.conns[n].get("dn")), None), "lijnnr": next((p.conns[n]["lijnnr"] for n, _ in keten if p.conns[n].get("lijnnr")), None)})
    return uit


def poorttal(p: Project, i: str) -> int:
    """aantal aansluitingen voor het proces; stuursignaal, lucht en lek tellen niet mee"""
    if p.items[i]["type"] == "mixproof":
        return 4
    return sum(q["naam"] not in S.HULPPOORT and q.get("medium") != "signaal" for q in p.poortlijst(i))


def _pagina(p: Project, s: str, n: int, koppel: dict) -> dict:
    kop = p.sheets[s]
    x0, y0, x1, y1 = kop["extent"]
    f = lambda v: round(max(0.0, min(1.0, v)), 4)
    nb = lambda b: [f((b[0] - x0) / ((x1 - x0) or 1)), f((b[1] - y0) / ((y1 - y0) or 1)), f((b[2] - x0) / ((x1 - x0) or 1)), f((b[3] - y0) / ((y1 - y0) or 1))]
    E = {"schema_version": "1.0", "page": n, "sheet": {"drawing_number": s, "title": kop["titel"], "revision": str(kop["rev"]), "drawing_type": "pid", "issue_status": "as-built (DXF)"},
         "equipment": [], "components": [], "instruments": [], "lines": [], "signals": [], "off_page_connectors": [], "boundaries": [], "unreadable": []}
    nm, inst, k, meet, mlijn = {}, set(), 0, [], collections.defaultdict(list)
    gebruikt = collections.Counter(i["tag"] for i in (p.items[j] for j in p.per_sheet[s]) if i.get("tag"))
    for i in sorted(p.per_sheet[s]):
        it, t = p.items[i], p.items[i]["type"]
        kort_ = i.split(":", 1)[1]
        if t == "knoop":
            if len(p.aan[i]) != 2 or len({p.conns[c]["medium"] for c in p.aan[i]}) > 1:
                nm[i] = kort_
                E["components"].append({"id": kort_, "kind": "tee", "notes": "T-stuk", "confidence": 0.9, "bbox": nb(it["bb"])})
        elif t in ("eind", "grens"):
            nm[i] = kort_
            E["boundaries"].append({"id": kort_, "name": (it.get("opm") or EINDSOORT.get(it.get("eind") or "", "")) if t == "grens" else f"open einde {s} {kort_}", "direction": "sink", "confidence": .8 if t == "grens" else .3, "bbox": nb(it["bb"])})
        elif t == "verwijzing":
            r, l = it.get("ref") or {}, koppel.get(i, [])
            basis = {"name": r.get("naam") or None, "bbox": nb(it["bb"]), "confidence": .85}
            if len(l) > 1:
                nm[i] = kort_
                E["components"].append({"id": kort_, "kind": "tee", "notes": "verwijzing met meer bestemmingen", "confidence": .8, "bbox": nb(it["bb"])})
                for m, (code, ander, uitw) in enumerate(l):
                    E["off_page_connectors"].append({"id": f"{kort_}-{m + 1}", "direction": "out" if uitw else "in", "other_drawing": ander, "line_number": code, **basis})
                    k += 1
                    E["lines"].append({"id": f"K{k}", "from": kort_ if uitw else f"{kort_}-{m + 1}", "to": f"{kort_}-{m + 1}" if uitw else kort_, "path": [], "flow_direction": "inferred", "confidence": .8})
            else:
                nm[i] = kort_
                o = {"id": kort_, "direction": r.get("richting") == "uit" and "out" or "in", "other_drawing": r.get("tekening"), "other_item": r.get("code"), **basis}
                if l:
                    o.update(direction="out" if l[0][2] else "in", other_drawing=l[0][1], line_number=l[0][0])
                E["off_page_connectors"].append(o)
        elif t == "instrument":
            nm[i] = it["tag"] if it.get("tag") and gebruikt[it["tag"]] == 1 else kort_
            inst.add(nm[i])
            fn = [x for x in it.get("functies") or [] if x]
            e = {"id": nm[i], "location": "field", "bbox": nb(it["bb"]), "confidence": .85, "notes": "functies: " + "/".join(fn)}
            if it.get("tag"):
                e["tag"] = it["tag"]
            else:
                e["function"] = (re.sub(r"[^A-Za-z]", "", fn[0]) if fn else "")[:4] or "X"
            meet.append((e, it))
            E["instruments"].append(e)
        else:
            cat, kind = S.TYPES[t][:2] if t in S.TYPES else ("hulpstuk", "other")
            nm[i] = it["tag"] if it.get("tag") and gebruikt[it["tag"]] == 1 else kort_
            e = {"id": nm[i], "kind": kind, "bbox": nb(it["bb"]), "confidence": .9 if it.get("tag") else .8,
                 "attributes": {"cad_block": it.get("blok") or "", "soort": S.naam(t), "poorten": ",".join(q["naam"] for q in p.poortlijst(i)),
                                "standen": "; ".join(f"{a}: " + (" + ".join("=".join(g) for g in gs) or "geen doorgang") for a, gs in (it.get("standen") or {}).items())}}
            if cat == "klep" and (np := poorttal(p, i)) in (2, 3, 4):
                e["attributes"]["number_of_ports"] = np
            if it.get("tag"):
                e["tag"] = it["tag"]
            e["notes" if kind in ZONDER_NAAM else "name"] = it.get("opm") or S.naam(t)
            E["equipment" if cat == "apparaat" else "components"].append(e)
        if t != "verwijzing" and i in nm:  # direct gekoppeld aan een andere tekening, zonder vlag
            for m, (code, ander, uitw) in enumerate(koppel.get(i, [])):
                o = f"{kort_}-{m + 1}"
                E["off_page_connectors"].append({"id": o, "direction": "out" if uitw else "in", "other_drawing": ander, "line_number": code, "name": None, "bbox": nb(it["bb"]), "confidence": .85})
                k += 1
                E["lines"].append({"id": f"K{k}", "from": nm[i] if uitw else o, "to": o if uitw else nm[i], "path": [], "flow_direction": "inferred", "confidence": .8})
    lijnen = strengen(p, s)
    for e, it in meet:
        if it.get("meet") in nm:
            e["measures"] = {"item": nm[it["meet"]]}
        elif it.get("meet_xy"):
            d = [q for q in p.bij(s, *it["meet_xy"], 2) if q[1]["medium"] != "signaal" and q[1]["geom"]]
            if d:
                mlijn[d[0][1]["id"]].append(e)
    for l in lijnen:
        a, b = nm.get(l["van"][0]), nm.get(l["naar"][0])
        if not a or not b:
            # lus van tussenpunten zonder T-stuk of overgang van medium: het punt alsnog opnemen
            for q in (l["van"][0], l["naar"][0]):
                if q not in nm:
                    nm[q] = q.split(":", 1)[1]
                    E["components"].append({"id": nm[q], "kind": "tee", "notes": "leidingpunt", "confidence": .8, "bbox": nb(p.items[q]["bb"])})
            a, b = nm[l["van"][0]], nm[l["naar"][0]]
        if l["medium"] == "signaal":
            if (a in inst or b in inst) and p.items[l["van"][0]]["type"] != "eind" and p.items[l["naar"][0]]["type"] != "eind":
                E["signals"].append({"from": a, "to": b, "type": "electrical", "purpose": "unknown", "confidence": .75})
            continue
        va, na = (l["van"], l["naar"]) if l["richting"] != -1 else (l["naar"], l["van"])
        k += 1
        for c in l["stukken"]:
            for e in mlijn.get(c, ()):
                e["measures"] = {"line": f"L{k}"}
        E["lines"].append({"id": f"L{k}", "line_number": l["lijnnr"], "size": l["dn"], "service": S.MEDIA.get(l["medium"], l["medium"]), "from": nm[va[0]], "to": nm[na[0]], "path": [],
                           "flow_direction": "shown" if l["getekend"] and l["richting"] else "inferred", "confidence": .9 if l["richting"] else .7,
                           "notes": f"poorten: {nm[va[0]]}.{va[1] or '-'} -> {nm[na[0]]}.{na[1] or '-'}" + ("" if l["richting"] else "; stroomrichting onbekend")})
    return E


def dexpi(p: Project, map_: Path, sheets: list[str] | None = None) -> dict:
    from .vendor.pidkg.build import build_graph
    from .vendor.pidkg.dexpi import export_dexpi
    from .vendor.pidkg.models import PageExtraction
    sheets = sorted(sheets or p.sheets)
    koppel = collections.defaultdict(list)
    for n, c in enumerate(sorted((c for c in p.conns.values() if not c["geom"]), key=lambda c: c["id"]), 1):
        sa, sb = p.items[c["a"]]["sheet"], p.items[c["b"]]["sheet"]
        if sa in sheets and sb in sheets:
            om = c["dir"] == -1
            koppel[c["a"]].append((f"K{n:04d}", sb, not om))
            koppel[c["b"]].append((f"K{n:04d}", sa, om))
    pag = [PageExtraction.model_validate(_pagina(p, s, n, koppel)) for n, s in enumerate(sheets, 1)]
    naam = p.meta.get("naam", p.pad.stem if p.pad else "project")
    kg = build_graph(pag, re.sub(r"\W+", "-", naam.lower()).strip("-") or "project", naam, "DXF")
    r = export_dexpi(kg, map_)
    gekoppeld = sum(1 for n in kg.nodes if n.type == "OffPageConnector" and n.attributes.get("linked_to"))
    return {"goed": r.ok, "status": r.status, "fouten": [str(e) for e in r.errors[:20]], "waarschuwingen": r.warning_count, "objecten": r.objects, "xsd": r.xsd_status, "model": r.model_status,
            "koppelingen": gekoppeld, "issues": dict(collections.Counter(f"{i['severity']}:{i.get('code') or i.get('type')}" for i in kg.issues))}


def model(p: Project) -> dict:
    """het volledige model, inclusief poorten, standen en herkomst"""
    it = {}
    for i, o in sorted(p.items.items()):
        d = {k: v for k, v in o.items() if v not in (None, "", {}, []) and k not in ("id", "gezien")}
        d["naam"] = p.label(i)
        if o["type"] in S.TYPES:
            d["poorten"] = [{k: v for k, v in q.items() if k != "item"} for q in p.poortlijst(i)]
        it[i] = d
    return {"formaat": "dexpi-engineering", "versie": __version__, "gemaakt": dt.datetime.now().isoformat(timespec="seconds"), "soorten": {k: v[2] for k, v in S.TYPES.items()},
            "tekeningen": p.sheets, "onderdelen": it, "leidingen": sorted(p.conns.values(), key=lambda c: c["id"])}


def _csv(pad: Path, kop: list[str], rijen):
    with open(pad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(kop)
        w.writerows(rijen)


def alles(p: Project, map_: Path) -> dict:
    map_.mkdir(parents=True, exist_ok=True)
    with p.slot:
        (map_ / "model.json").write_text(json.dumps(model(p), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        _csv(map_ / "onderdelen.csv", ["Tekening", "Tag", "Soort", "CAD-blok", "Poorten", "Opmerking", "Id"],
             ([i["sheet"], i.get("tag") or "", S.naam(i["type"]), i.get("blok") or "", ", ".join(q["naam"] for q in p.poortlijst(i["id"])), i.get("opm") or "", i["id"]]
              for i in sorted(p.items.values(), key=lambda i: (i["sheet"], i.get("tag") or "~", i["id"])) if i["type"] not in NODE))
        plek = lambda e: (p.label(e[0]), e[1])
        _csv(map_ / "leidingen.csv", ["Tekening", "Van", "Poort", "Naar", "Poort", "Medium", "Richting", "DN", "Leidingnummer"],
             ([s, *plek(l["van"]), *plek(l["naar"]), S.MEDIA.get(l["medium"], l["medium"]), {1: "van → naar", -1: "naar → van", 2: "beide"}.get(l["richting"], ""), l["dn"] or "", l["lijnnr"] or ""]
              for s in sorted(p.sheets) for l in strengen(p, s)))
        _csv(map_ / "sensoren.csv", ["Tekening", "Tag", "Soort", "Meet aan", "Id"],
             ([i["sheet"], i.get("tag") or "", S.sensornaam(i.get("tag"), i.get("functies")), p.label(i["meet"]) if i.get("meet") else "leiding" if i.get("meet_xy") else "", i["id"]]
              for i in sorted(p.items.values(), key=lambda i: (i["sheet"], i.get("tag") or "~", i["id"])) if i["type"] == "instrument"))
        _csv(map_ / "open_einden.csv", ["Tekening", "X", "Y", "Medium"],
             ([i["sheet"], *map(lambda v: round(v, 1), midden(i)), next((S.MEDIA[p.conns[c]["medium"]] for c in p.aan[i["id"]]), "")] for i in sorted(p.einden(), key=lambda i: i["id"])))
        _csv(map_ / "wijzigingen.csv", ["Nr", "Tijd", "Wie", "Tekening", "Wat", "Waarom", "Zekerheid", "Status"],
             ([c["id"], c["tijd"], c["wie"], c["sheet"], c["titel"], c["reden"], c["zeker"], {"ok": "goed", "nieuw": "nog niet nagekeken", "terug": "teruggedraaid"}.get(c["status"], c["status"])] for c in p.changes))
        r = dexpi(p, map_)
    if (map_ / "graph.dexpi.xml").exists():
        (map_ / "graph.dexpi.xml").replace(map_ / "fabriek.dexpi.xml")
    if (map_ / "dexpi_export_report.md").exists():
        (map_ / "dexpi_export_report.md").replace(map_ / "dexpi_controle.md")
    return {**r, "map": str(map_), "bestanden": sorted(f.name for f in map_.iterdir() if f.is_file())}
