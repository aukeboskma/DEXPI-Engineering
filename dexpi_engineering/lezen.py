"""DXF -> onderdelen, poorten en leidingen, precies zoals getekend.

Hier wordt niets gerepareerd. Alles wat niet aansluit komt eruit als 'eind';
herstel.py lost dat daarna op en legt elke reparatie vast.
Intern is y omhoog (zoals in CAD); de uitvoer heeft y omlaag (zoals op het scherm).
"""
from __future__ import annotations

import collections
import hashlib
import math
import re
from pathlib import Path

import ezdxf
import networkx as nx
from ezdxf import bbox as ebbox
from ezdxf import path as epath
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import soorten as S

RAND = 1.0  # mm rond een symbool waarbinnen een leiding aansluit (de poort zelf komt op het symbool)
SIGNAAL_OP = {"instrument", "verwijzing", "pomp", "centrifuge", "roerwerk", "ventilator", "onbekend"}  # en kleppen
EINDROL = {"afvoer", "verwijzing", "lekpunt", "instrument"}


def bbafst(b, c) -> float:
    dx = max(b[0] - c[2], 0, c[0] - b[2])
    dy = max(b[1] - c[3], 0, c[1] - b[3])
    return math.hypot(dx, dy)


def tekeningnaam(pad: str) -> tuple[str, str, int]:
    """'1235 Thermiseur Rev22.dxf' -> ('1235', 'Thermiseur', 22)"""
    stam = Path(pad).stem.replace("_", " ")
    rev = re.search(r"\brev\.?\s*(\d+)", stam, re.I) or re.search(r"rev(\d+)", stam, re.I)
    m = re.match(r"\s*(\d{4})\b[\s\-]*(.*)", stam)
    nr, rest = (m.group(1), m.group(2)) if m else (stam.strip()[:40], "")
    titel = re.sub(r"\s*rev\.?\s*\d+.*$", "", rest, flags=re.I).strip(" -")
    return nr, titel or nr, int(rev.group(1)) if rev else 0


# ---------------------------------------------------------------- 1. DXF uitlezen
def _punten(e):
    t = e.dxftype()
    if t == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
    if t in ("LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"):
        return [(v.x, v.y) for v in epath.make_path(e).flattening(0.05)]
    return None


def lees_dxf(pad: str, eigen_blokken: dict[str, str] | None = None) -> dict:
    try:
        doc = ezdxf.readfile(pad)
    except ezdxf.DXFStructureError:
        from ezdxf import recover
        doc, _ = recover.readfile(pad)
    msp = doc.modelspace()
    zichtbaar = {l.dxf.name for l in doc.layers if l.is_on() and not l.is_frozen()}
    segs, ins, texts, leaders, geom, splines = [], [], [], [], [], []
    opschrift = []  # zichtbare teksten in blokken (vlaggen, instrumenten): alleen om te tonen
    for e in msp:
        if e.dxf.layer not in zichtbaar:
            continue
        laag, t = S.kort(e.dxf.layer), e.dxftype()
        if t == "INSERT":
            attrs = {a.dxf.tag: a.dxf.text for a in e.attribs}
            for a in e.attribs:
                tx = a.dxf.text.strip()
                if tx.strip(" .") and not a.is_invisible and a.dxf.layer in zichtbaar | {"0"}:
                    opschrift.append({"text": tx, "ins": (a.dxf.insert.x, a.dxf.insert.y), "rot": round(a.dxf.get("rotation", 0), 1), "h": round(a.dxf.get("height", 2.5), 2)})
            vg: list = []

            def loop(ent, diep):
                try:
                    delen = list(ent.virtual_entities())
                except Exception:
                    return
                for v in delen:
                    t2 = v.dxftype()
                    if t2 == "INSERT":
                        if diep < 4:
                            loop(v, diep + 1)
                        continue
                    p = None
                    try:
                        if t2 in ("SOLID", "TRACE", "3DFACE"):
                            p = [(q.x, q.y) for q in (v.dxf.vtx0, v.dxf.vtx1, v.dxf.vtx3, v.dxf.vtx2, v.dxf.vtx0)]
                        else:
                            p = _punten(v)
                    except Exception:
                        p = None
                    if p and len(p) > 1:
                        vg.append([(round(x, 3), round(y, 3)) for x, y in p])
            loop(e, 0)
            xs = [p[0] for g in vg for p in g]
            ys = [p[1] for g in vg for p in g]
            bb = [min(xs), min(ys), max(xs), max(ys)] if xs else None
            if bb and max(bb[2] - bb[0], bb[3] - bb[1]) > 400:
                bb = None  # tekenkader
            ins.append({"h": e.dxf.handle, "blok": S.kort(e.dxf.name), "ins": (e.dxf.insert.x, e.dxf.insert.y),
                        "rot": round(e.dxf.get("rotation", 0), 1), "spiegel": e.dxf.get("xscale", 1) * e.dxf.get("yscale", 1) < 0,
                        "bb": bb, "attrs": attrs, "type": S.herken(e.dxf.name, attrs, eigen_blokken)})
            geom += [{"h": e.dxf.handle, "pts": g} for g in vg]
            continue
        if t in ("TEXT", "MTEXT"):
            try:
                tx = e.dxf.text if t == "TEXT" else e.plain_text()
                b = ebbox.extents([e])
                bb = [b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y]
            except Exception:
                continue
            # 'CV 100101' en 'CV100101' zijn dezelfde tag
            tx = re.sub(r"^(m?[A-Z]{1,5}) (?=\d{6}[A-Z]?$)", r"\1", tx.strip())
            if tx.strip():
                texts.append({"laag": laag, "text": tx.strip(), "bb": bb, "ins": (e.dxf.insert.x, e.dxf.insert.y), "rot": round(e.dxf.get("rotation", 0), 1),
                              "h": round(e.dxf.get("height", bb[3] - bb[1]) if t == "TEXT" else e.dxf.get("char_height", 2.5), 2)})
            continue
        if t == "LEADER":
            leaders.append([(v[0], v[1]) for v in e.vertices])
            continue
        try:
            p = _punten(e)
        except Exception:
            p = None
        if not p or len(p) < 2:
            continue
        geom.append({"laag": laag, "pts": [(round(x, 3), round(y, 3)) for x, y in p]})
        med = S.LAAG_MEDIUM.get(laag)
        if med and t == "SPLINE":  # slang: grof volgen, alleen de verbinding telt
            splines.append((med, [(v.x, v.y) for v in epath.make_path(e).flattening(0.5)]))
        elif med and t in ("LINE", "LWPOLYLINE", "POLYLINE"):
            segs += [(med, a, b) for a, b in zip(p, p[1:]) if math.dist(a, b) > 1e-6]
    # slang die óp een recht leidingstuk eindigt: aansluiten op het uiteinde van dat stuk
    for med, sp in splines:
        if len(sp) < 2:
            continue
        for eind, vlg in ((0, 1), (-1, -2)):
            raak = [s for s in segs if LineString(s[1:]).distance(Point(sp[eind])) < 0.5]
            if raak and not any(math.dist(sp[eind], q) < 0.3 for s in raak for q in s[1:]):
                sp[eind] = min(raak[0][1:], key=lambda q: math.dist(q, sp[vlg]))
        segs += [(med, a, b) for a, b in zip(sp, sp[1:]) if math.dist(a, b) > 1e-6]
    return {"segs": segs, "ins": ins, "texts": texts, "leaders": leaders, "geom": geom, "opschrift": opschrift}


# ---------------------------------------------------------------- 2. onderdelen die als losse lijnen getekend zijn
def _losse_symbolen(R: dict) -> None:
    ins, geom, texts = R["ins"], R["geom"], R["texts"]
    los = [g for g in geom if "h" not in g and g["laag"] not in S.LAAG_MEDIUM]
    dichtbij = [i["bb"] for i in ins if i["bb"] and i["type"] in S.TYPES]
    # klephuis als losse lijnen met alleen een aandrijving als blok
    for n, i in enumerate([i for i in ins if i["blok"] == "FK0115" and i["bb"]]):
        x0, y0, x1, y1 = i["bb"]
        if (x1 - x0) <= (y1 - y0) or any(bbafst(i["bb"], b) < 1.5 for b in dichtbij):
            continue
        cx = (x0 + x1) / 2
        lijf = [cx - 2.5, y0 - 7.5, cx + 2.5, y0]
        if any(all(lijf[0] - .2 <= px <= lijf[2] + .2 and lijf[1] - .2 <= py <= lijf[3] + .2 for px, py in g["pts"]) for g in los):
            ins.append({"h": "K" + i["h"], "blok": "FK0039", "ins": (cx, y0 - 5), "rot": 0, "spiegel": False, "bb": lijf,
                        "attrs": {}, "type": "zitting", "opm": "klephuis is als losse lijnen getekend"})
    # apparaat als losse lijnen: apparaattag in een omtrek
    soort = {"TA": "tank", "WW": "wisselaar", "CF": "centrifuge", "BF": "centrifuge", "PU": "pomp", "EH": "verwarmer", "WB": "vat"}
    blok = [i for i in ins if i["bb"] and S.cat(i["type"]) == "apparaat"]
    tags = [t for t in texts if S.is_taglaag(t["laag"]) and S.TAG.fullmatch(t["text"]) and t["text"][:2] in soort]
    if any(b["type"] == "centrifuge" for b in blok):
        tags = [t for t in tags if not re.fullmatch(r"CF\d{4}", t["text"])]
    lijnen = [LineString(g["pts"]) for g in los if not S.is_taglaag(g["laag"]) and g["laag"] not in {"CP_Text", "Verwijzing", "Annotation", "Kalibratie", "CP_Quest1"}]
    if not (lijnen and tags):
        return
    vl = unary_union([l.buffer(0.4) for l in lijnen])
    vl = list(vl.geoms) if hasattr(vl, "geoms") else [vl]
    boom = STRtree(vl)
    for t in tags:
        cx, cy = (t["bb"][0] + t["bb"][2]) / 2, (t["bb"][1] + t["bb"][3]) / 2
        c = [cx, cy, cx, cy]
        if any(bbafst(b["bb"], c) < 2 for b in blok):
            continue
        if t["text"][:2] == "PU" and any(b["type"] == "pomp" and bbafst(b["bb"], c) < 25 for b in blok):
            continue
        best = None
        for k in boom.query(Point(cx, cy).buffer(25)):
            b = vl[k].bounds
            groot, afst = max(b[2] - b[0], b[3] - b[1]), bbafst(b, c)
            if 12 <= groot <= 300 and afst <= 15:
                sc = (afst, (b[2] - b[0]) * (b[3] - b[1]))
                if best is None or sc < best[0]:
                    best = (sc, list(b))
        if best:
            ins.append({"h": "L" + t["text"], "blok": "", "ins": (cx, cy), "rot": 0, "spiegel": False, "bb": best[1], "attrs": {"NAME": t["text"]},
                        "type": soort[t["text"][:2]], "opm": "als losse lijnen getekend"})


def _dakjes(R: dict) -> None:
    """Twee korte schuine lijntjes in de vorm van een dakje zijn geen leiding.

    Boven het einde van een leiding, of los boven op een tank, is het een ontluchting. Loopt er een CIP-leiding
    doorheen de tank in, dan hoort het dakje bij de tekening van de tank zelf.
    """
    K = lambda q: (round(q[0], 1), round(q[1], 1))
    punt = collections.Counter(K(q) for _, a, b in R["segs"] for q in (a, b))
    los = [(None, a, b) for g in R["geom"] if "h" not in g and g["laag"] not in S.LAAG_MEDIUM and len(g["pts"]) <= 4 for a, b in zip(g["pts"], g["pts"][1:])]
    top = collections.defaultdict(list)
    for s in R["segs"] + los:
        a, b = sorted(s[1:], key=lambda q: q[1])  # a = voet, b = top
        if b[1] - a[1] > .3 and abs(b[0] - a[0]) > .3 and math.dist(a, b) < 6 and (s[0] is None or punt[K(a)] == 1):
            top[(s[0], *K(b))].append((s, a, b))
    weg, dak = [], []
    for l in top.values():
        for n, (s, a, b) in enumerate(l):
            for t, c, _ in l[n + 1:]:
                if abs(a[1] - c[1]) < .1 and abs(a[0] + c[0] - 2 * b[0]) < .1:
                    weg += [id(s), id(t)]
                    if abs(a[0] - c[0]) > 4 and b[1] - a[1] > 1:
                        dak.append((b, [min(a[0], c[0]), a[1], max(a[0], c[0]), b[1]]))
    R["segs"] = [s for s in R["segs"] if id(s) not in weg]
    tanks = [i for i in R["ins"] if i["bb"] and i["type"] in ("tank", "vat")]
    vent = [i["bb"] for i in R["ins"] if i["bb"] and i["type"] == "ontluchting"]
    for n, (t, bb) in enumerate(dak):
        if any(bbafst(bb, v) < 1 for v in vent):
            continue
        x, y = t
        tank = next((k for k in tanks if k["bb"][0] < x < k["bb"][2] and k["bb"][1] < y < k["bb"][3] + 10), None)
        # staande leiding die net onder de nok ophoudt
        onder = [(q, k) for k, s in enumerate(R["segs"]) for q, o in (s[1:], s[:0:-1]) if abs(q[0] - x) < .6 and abs(o[0] - q[0]) < .05 and .3 < y - q[1] < 7 and o[1] < q[1] and s[0] not in ("signaal", "cip")]
        nieuw = {"h": f"D{n}_{round(x)}_{round(y)}", "blok": "", "ins": t, "rot": 0, "spiegel": False, "bb": bb, "attrs": {}, "type": "ontluchting", "opm": "als dakje getekend"}
        if tank:
            if y <= tank["bb"][3] or any(abs(q[0] - x) < 1 and y - 12 < q[1] < y + 1 for s in R["segs"] for q in s[1:]):
                continue
            nieuw["in_tank"] = tank["h"]
        elif onder:
            q, k = max(onder, key=lambda o: o[0][1])
            if punt[K(q)] > 1:
                continue
            med, a, b = R["segs"][k]
            R["segs"][k] = (med, *((p[0], y) if p == q else p for p in (a, b)))
        else:
            continue
        for g in R["geom"]:  # de lijntjes horen nu bij dit symbool
            if "h" not in g and all(bb[0] - .1 <= q[0] <= bb[2] + .1 and bb[1] - .1 <= q[1] <= bb[3] + .1 for q in g["pts"]):
                g["h"] = nieuw["h"]
        vent.append(bb)
        R["ins"].append(nieuw)


def _lekbakken(R: dict) -> None:
    """Een open U onder lekvrije kleppen met één afvoer eronder is een lekbak, en geen leiding met twee open einden."""
    kleppen = [i for i in R["ins"] if i["bb"] and S.cat(i["type"]) == "klep"]
    punten = [i["bb"] for i in R["ins"] if i["bb"] and i["type"] == "lekpunt"]
    K = lambda q: (round(q[0], 1), round(q[1], 1))
    los = [(None, a, b) for g in R["geom"] if "h" not in g and g["laag"] not in S.LAAG_MEDIUM and not S.is_taglaag(g["laag"]) for a, b in zip(g["pts"], g["pts"][1:])]
    for pijp, lijnen in ((True, R["segs"]), (False, los)):
        n = collections.Counter(K(q) for _, *ab in lijnen for q in ab)
        staand, liggend = collections.defaultdict(list), collections.defaultdict(list)
        for s in lijnen:
            (xa, ya), (xb, yb) = s[1:]
            if abs(xa - xb) < .05 and abs(ya - yb) > .5:
                staand[round(min(ya, yb), 1)].append((xa, max(ya, yb), s))
            elif abs(ya - yb) < .05 and abs(xa - xb) > .05:
                liggend[round(ya, 1)].append((min(xa, xb), max(xa, xb), s))
        for y, poten in staand.items():
            poten = sorted((p for p in poten if 1 < p[1] - y < 9 and n[K((p[0], p[1]))] == 1), key=lambda p: p[0])
            for l, r in zip(poten, poten[1:]):
                # de bodem loopt van poot tot poot
                x = l[0]
                for a, b, _ in sorted(liggend.get(y, ()), key=lambda h: h[:2]):
                    if l[0] - .1 <= a <= x + .1 and b <= r[0] + .1:
                        x = max(x, b)
                if x < r[0] - .1 or r[0] - l[0] < 8 or abs(l[1] - r[1]) > 3:
                    continue
                onder = [s for s in lijnen if abs(s[1][0] - s[2][0]) < .05 and l[0] - .1 <= s[1][0] <= r[0] + .1 and abs(max(s[1][1], s[2][1]) - y) < .1]
                if len({K(s[1]) for s in onder}) != 1:
                    continue
                voet = min(onder[0][1:], key=lambda q: q[1])
                punt = any(bbafst(b, [*voet, *voet]) < 2 for b in punten)
                top = max(l[1], r[1])
                boven = [k for k in kleppen if k["type"] == "mixproof" and l[0] < (k["bb"][0] + k["bb"][2]) / 2 < r[0] and -7 < k["bb"][1] - top < 12]
                if not (punt or boven):
                    continue
                h = f"B{round(l[0], 1)}_{round(y, 1)}"
                R["geom"].append({"pts": [(l[0], l[1]), (l[0], y), (r[0], y), (r[0], r[1])], "laag": "0", "h": h})
                R["ins"].append({"h": h, "blok": "", "ins": (l[0], y), "rot": 0, "spiegel": False, "bb": [l[0], y, r[0], top], "attrs": {}, "type": "lekbak",
                                 "opm": "als losse lijnen getekend", "bodem": [l[0], y - .3, r[0], y + .3], "boven": [k["h"] for k in boven]})
                if pijp:  # ook stukjes die er dubbel onder liggen
                    vorm = LineString([(l[0], top), (l[0], y), (r[0], y), (r[0], top)]).buffer(.06)
                    R["segs"] = [s for s in R["segs"] if s[0] != l[2][0] or not vorm.covers(LineString(s[1:]))]
                    if punt:  # de afvoer van de bak is geen productleiding
                        R["segs"] = [("overig", *s[1:]) if any(s is o for o in onder) else s for s in R["segs"]]
                elif punt:
                    R["segs"].append(("overig", (voet[0], y), voet))


def _losse_septums(R: dict) -> None:
    """Monsterpunt (septum) dat met losse lijntjes getekend is: een vakje van 5 x 2,5 met maatstreepjes."""
    bekend = [i["bb"] for i in R["ins"] if i["bb"] and i["type"] in ("monsterpunt", "monster")]
    los = [g["pts"] for g in R["geom"] if "h" not in g]
    for n, g in enumerate(p for p in los if len(p) == 5 and p[0] == p[-1]):
        x0, y0, x1, y1 = min(p[0] for p in g), min(p[1] for p in g), max(p[0] for p in g), max(p[1] for p in g)
        w, h = x1 - x0, y1 - y0
        if not (abs(max(w, h) - 5) < .3 and abs(min(w, h) - 2.5) < .3) or any(bbafst([x0, y0, x1, y1], b) < 1 for b in bekend):
            continue
        rek = [x0 - 2.6, y0 - .1, x1 + 2.6, y1 + .1] if w > h else [x0 - .1, y0 - 2.6, x1 + .1, y1 + 2.6]
        inn = [q for q in los if all(rek[0] <= x <= rek[2] and rek[1] <= y <= rek[3] for x, y in q)]
        if sum(len(q) == 2 and all(x0 - .1 <= x <= x1 + .1 and y0 - .1 <= y <= y1 + .1 for x, y in q) for q in inn) < 3:
            continue
        P = [p for q in inn for p in q]
        bb = [min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P)]
        R["ins"].append({"h": f"S{round(x0, 1)}_{round(y0, 1)}", "blok": "", "ins": (x0, y0), "rot": 0, "spiegel": False, "bb": bb, "attrs": {}, "type": "monsterpunt", "opm": "als losse lijnen getekend"})
        R["segs"] = [s for s in R["segs"] if not all(rek[0] <= x <= rek[2] and rek[1] <= y <= rek[3] for x, y in s[1:])]


# ---------------------------------------------------------------- 3. leidingen -> graaf
def _dubbel(segs: list) -> list:
    """dezelfde lijn staat soms ook op de algemene servicelaag: dan telt de laag die wel zegt wat het is"""
    ander = collections.defaultdict(list)
    ligt = lambda a, b: ("h", round(a[1] * 20)) if abs(a[1] - b[1]) < .02 else ("v", round(a[0] * 20)) if abs(a[0] - b[0]) < .02 else None
    for med, a, b in segs:
        if med not in ("service", "signaal") and (k := ligt(a, b)):
            n = 0 if k[0] == "h" else 1
            ander[k].append(tuple(sorted((a[n], b[n]))))
    uit = []
    for med, a, b in segs:
        k = ligt(a, b)
        if med != "service" or k not in ander:
            uit.append((med, a, b))
            continue
        n = 0 if k[0] == "h" else 1
        rest = [tuple(sorted((a[n], b[n])))]
        for p, q in ander[k]:
            rest = [d for x, y in rest for d in (((x, min(y, p)), (max(x, q), y)) if min(y, q) - max(x, p) > .5 else ((x, y),)) if d[1] - d[0] > .05]
        for x, y in rest:
            uit.append((med, (x, a[1]), (y, a[1])) if n == 0 else (med, (a[0], x), (a[0], y)))
    return uit


def _graaf(R: dict) -> nx.MultiGraph:
    segs = R["segs"]
    leg = re.compile(r"(product( ?- ?cip)?( door derde[rn]?)?|water|stoom|heet ?water|cip|ijs ?water|accu ?water|condensaat|lucht|perslucht|wei|room|retour|aanvoer)", re.I)
    lt = [t for t in R["texts"] if leg.fullmatch(t["text"])]
    lt = [t for t in lt if sum(math.dist(t["ins"], u["ins"]) < 120 for u in lt) >= 3]
    if lt:  # leidinglegenda telt niet mee
        z = [box(t["ins"][0] - 70, t["ins"][1] - 4, t["ins"][0] + 2, t["ins"][1] + 9) for t in lt]
        segs = [s for s in segs if not any(q.contains(Point(s[1])) and q.contains(Point(s[2])) for q in z)]
    # overlappende rechte stukken samenvoegen
    uit, grp = [], collections.defaultdict(list)
    for med, (x1, y1), (x2, y2) in segs:
        if abs(y1 - y2) < 0.02:
            grp[(med, "h", round(y1 * 20))].append((min(x1, x2), max(x1, x2), y1))
        elif abs(x1 - x2) < 0.02:
            grp[(med, "v", round(x1 * 20))].append((min(y1, y2), max(y1, y2), x1))
        else:
            uit.append((med, (x1, y1), (x2, y2)))
    for (med, r, _), iv in grp.items():
        iv.sort()
        cur = list(iv[0])
        klaar = []
        for a, b, c in iv[1:]:
            if a <= cur[1] + 0.01:
                cur[1] = max(cur[1], b)
            else:
                klaar.append(cur)
                cur = [a, b, c]
        klaar.append(cur)
        uit += [(med, (a, c), (b, c)) if r == "h" else (med, (c, a), (c, b)) for a, b, c in klaar]
    uit = _dubbel(uit)
    K = lambda p: (round(p[0], 2), round(p[1], 2))
    G = nx.MultiGraph()
    per = collections.defaultdict(list)
    for med, a, b in uit:
        per[med].append(LineString([a, b]))
    for med, ls in per.items():
        pts = [Point(q) for l in ls for q in (l.coords[0], l.coords[-1])]
        boom = STRtree(pts)
        for l in ls:
            snij = sorted({l.project(pts[k]) for k in boom.query(l.buffer(0.05)) if l.distance(pts[k]) < 0.05 and 0.01 < l.project(pts[k]) < l.length - 0.01})
            d = [0, *snij, l.length]
            for a, b in zip(d, d[1:]):
                if b - a > 1e-3:
                    pa, pb = l.interpolate(a), l.interpolate(b)
                    u, v = K((pa.x, pa.y)), K((pb.x, pb.y))
                    if u != v and not any(dd["med"] == med for dd in (G.get_edge_data(u, v) or {}).values()):
                        G.add_edge(u, v, med=med)
    return G


# ---------------------------------------------------------------- 4. poorten, tags, model
def _lokaal(s: dict, x: float, y: float) -> tuple[float, float]:
    a = math.radians(-s["rot"])
    dx, dy = x - s["ins"][0], y - s["ins"][1]
    return (dx * math.cos(a) - dy * math.sin(a)) * (-1 if s["spiegel"] else 1), dx * math.sin(a) + dy * math.cos(a)


def _richting(s: dict, vx: float, vy: float) -> str:
    a = math.radians(s["rot"])
    vx *= -1 if s["spiegel"] else 1
    x, y = vx * math.cos(a) - vy * math.sin(a), vx * math.sin(a) + vy * math.cos(a)
    return ("R" if x > 0 else "L") if abs(x) > abs(y) else ("B" if y > 0 else "O")


def zijde(b, x, y) -> str:
    d = {"L": abs(x - b[0]), "R": abs(x - b[2]), "O": abs(y - b[1]), "B": abs(y - b[3])}
    return min(d, key=d.get)


def _tags(R, SYM, metpoort):
    """tag <-> symbool, met leaders, passende soort en dichtstbijzijnde afstand"""
    texts = R["texts"]
    tags = [t for t in texts if S.is_taglaag(t["laag"]) and S.TAG.fullmatch(t["text"]) and not t["text"].startswith("PL")]
    tag: dict[str, str] = {}
    bron: dict[str, str] = {}
    for h, s in SYM.items():
        for k in ("NAME", "AL_CODE"):
            v = s["attrs"].get(k, "").strip()
            if v and s["type"] in S.TYPES:
                tag[h] = v
    bol = {h: s for h, s in SYM.items() if s["type"] == "instrument"}
    par = {h: h for h in bol}

    def wortel(x):
        while par[x] != x:
            x = par[x]
        return x
    bl = list(bol)
    for i, a in enumerate(bl):
        for b in bl[i + 1:]:
            if bbafst(bol[a]["bb"], bol[b]["bb"]) < 0.6:
                par[wortel(a)] = wortel(b)
    pijl = {}
    for L in R["leaders"]:
        for t in tags:
            for a, b in ((L[0], L[-1]), (L[-1], L[0])):
                if bbafst(t["bb"], [b[0] - 3, b[1] - 3, b[0] + 3, b[1] + 3]) < 1.0:
                    pijl[id(t)] = a
    kand = []
    for n, t in enumerate(tags):
        p, tb = S.voorvoegsel(t["text"]), t["bb"]
        if p in S.INSTR_TAGS:
            wens = {"LSHH": "LSH", "LSLL": "LSL", "MFT": "mFT"}.get(p, p)
            for h, s in bol.items():
                fn = s["attrs"].get("CTEXT", s["attrs"].get("PID_CODE", ""))
                kand.append((bbafst(tb, s["bb"]) + (0 if fn == wens else 3 if fn[:1] == wens[:1] else 30), 1, n, h))
            continue
        for h, s in SYM.items():
            if h in tag:
                continue
            c = S.cat(s["type"])
            if p in S.APP_TAGS:
                if c == "apparaat":
                    w = S.APP_TAGS[p]
                    kand.append((bbafst(tb, s["bb"]) + (0 if not w or s["type"] in w else 30), 0, n, h))
                continue
            if c not in ("klep", "hulpstuk") or s["type"] in ("afvoer", "sproeier"):
                continue
            d = bbafst(tb, s["bb"])
            if d > 40:
                continue
            if id(t) in pijl:
                q = pijl[id(t)]
                d = min(d, bbafst([q[0] - .5, q[1] - .5, q[0] + .5, q[1] + .5], s["bb"]))
            d += (0 if h in metpoort else 4) + (2 if c == "hulpstuk" else 0) + (8 if s["type"] == "onbekend" else 0)
            # regelklep hoort bij CV; een PV of HV hoort juist bij de klep ernaast
            if p == "CV":
                d += 0 if s["type"] == "regelklep" else 14
            elif p == "MN":
                d += 0 if s["type"] in ("monster", "monsterpunt") else 2 if s["blok"] in ("FK0037", "HALVE VARIVENT") else 14
            elif s["type"] in ("monster", "monsterpunt"):
                d += 14
            elif s["type"] == "regelklep" and p in ("PV", "HV", "VV"):
                d += 10
            if p == "F":
                d += -3 if s["blok"] in ("FE0027", "FE0028") else 6 if c == "klep" else 0
            kand.append((d, 0, n, h))
    kand.sort()
    gt, gs, itag = set(), set(tag), {}
    for d, inst, n, h in kand:
        if d > 25:
            break
        if n in gt or h in gs:
            continue
        gt.add(n)
        gs.add(h)
        (itag if inst else tag)[h] = tags[n]["text"]
    for t in texts:
        m = re.search(r"LOSPLAATS\s+(LP\d{6})", t["text"])
        if m:
            c = sorted((bbafst(t["bb"], s["bb"]), h) for h, s in SYM.items() if s["type"] == "tankwagen" and h not in gs)
            if c and c[0][0] < 40:
                gs.add(c[0][1])
                tag[c[0][1]] = m.group(1)
    fb = sorted((bbafst(t["bb"], s["bb"]), n, h) for n, t in enumerate(tags) if n not in gt and re.fullmatch(r"CF\d{4}", t["text"])
                for h, s in SYM.items() if h not in gs and s["type"] == "centrifuge")
    for d, n, h in fb:
        if d <= 200 and n not in gt and h not in gs:
            gt.add(n)
            gs.add(h)
            tag[h] = tags[n]["text"]
    # grote tank zonder tag: losse tekst erin, of een rij gelijke tanks op volgorde
    al = set(tag.values())
    groot = {h: s for h, s in SYM.items() if h not in gs and s["type"] in ("tank", "vat", "apparaat") and s["bb"][2] - s["bb"][0] > 30 and s["bb"][3] - s["bb"][1] > 40}
    los = sorted((t for t in texts if re.fullmatch(r"(TA|WB)\d{6}", t["text"]) and t["text"] not in al), key=lambda t: t["bb"][0])
    for t in los:
        c = [(t["bb"][0] + t["bb"][2]) / 2, (t["bb"][1] + t["bb"][3]) / 2] * 2
        inn = [h for h, s in groot.items() if h not in gs and bbafst(s["bb"], c) < 3]
        if len(inn) == 1 and t["text"] not in al:
            gs.add(inn[0])
            al.add(t["text"])
            tag[inn[0]] = t["text"]
    per = collections.defaultdict(list)
    for h in groot:
        if h not in gs:
            per[SYM[h]["blok"]].append(h)
    for hs in per.values():
        for pre in sorted({t["text"][:5] for t in los if t["text"] not in al}):
            tt = sorted({t["text"] for t in los if t["text"].startswith(pre) and t["text"] not in al})
            if len(hs) > 1 and len(tt) == len(hs):
                for h, x in zip(sorted(hs, key=lambda h: SYM[h]["bb"][0]), tt):
                    gs.add(h)
                    al.add(x)
                    tag[h] = x
                    bron[h] = "tag op volgorde van links naar rechts gekoppeld"
                break
    over = sorted({(t["text"], round(t["bb"][0], 1), round(t["bb"][1], 1)) for n, t in enumerate(tags) if n not in gt and t["text"] not in tag.values() and t["text"] not in itag.values()})
    # instrumenten: groepen bollen
    groep = collections.defaultdict(list)
    for h in bol:
        groep[wortel(h)].append(h)
    inst, bol2 = [], {}
    fn = lambda h: bol[h]["attrs"].get("CTEXT", bol[h]["attrs"].get("PID_CODE", "?"))
    for g, hs in groep.items():
        met = [h for h in hs if h in itag] or [hs[0]]
        eigen = {h: [h] for h in met}
        for h in hs:
            if h not in eigen:
                eigen[min(met, key=lambda m: (fn(h)[:1] != fn(m)[:1], bbafst(bol[h]["bb"], bol[m]["bb"])))].append(h)
        for m, lst in eigen.items():
            bb = [f(bol[h]["bb"][k] for h in lst) for k, f in enumerate((min, min, max, max))]
            inst.append({"h": m, "tag": itag.get(m), "bb": bb, "functies": [fn(h) for h in lst]})
            for h in lst:
                bol2[h] = m
    return tag, bron, inst, bol2, over


def parse_verwijzing(attrs: dict[str, str]) -> dict:
    """Vlaggen naar andere tekeningen: code, tekeningnummer en omschrijving."""
    if "CIP_CIRCUIT" in attrs:
        g = lambda k: (attrs.get(k) or "").strip()
        mt = re.search(r"(m?[A-Z]{2,4}\d{5,6})", g("PID"))
        md = re.match(r"(?:PID)?\s*(\d{4})", g("PID"))
        m2 = re.search(r"\b(\d{4})\b", g("OMSCHRIJVING1") + " " + g("OMSCHRIJVING2"))
        mc = re.match(r"CIP[+-]?\s*(\d{4})", g("CIP_CIRCUIT"))
        dwg = m2.group(1) if m2 else md.group(1) if md else mc.group(1) if mc and not mt else None
        return {"code": g("CONNR") or None, "tekening": dwg, "naam": " / ".join(v for v in (g("CIP_CIRCUIT"), g("OMSCHRIJVING1"), g("OMSCHRIJVING2")) if v),
                "circuit": g("CIP_CIRCUIT") or None, "doel_tag": mt.group(1) if mt else None}
    vals = [v.strip() for v in attrs.values() if v and v.strip() not in (".", "")]
    code = next((v for v in vals if re.fullmatch(r"[A-Z]{0,3}\d{1,3}[A-Z]{0,2}", v)), None)
    dwg, nm = None, []
    for v in vals:
        if v == code:
            continue
        m = re.match(r"^(?:P&ID\s*)?(\d{4})\b", v)
        if m and dwg is None:
            dwg = m.group(1)
            v = v[m.end():].strip(" -")
        if v:
            nm.append(v)
    return {"code": code, "tekening": dwg, "naam": " / ".join(nm)}


def _vlagrichting(s, pts, poort):
    """wijst de punt van de vlag naar de leiding toe, dan komt het product de tekening binnen"""
    if "Pijl" in s["blok"]:
        return "uit" if "uit" in s["blok"] else "in"
    b = s["bb"]
    if pts and poort:
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        lo = [p[1 - k] for p in pts if p[k] < b[k] + .6]
        hi = [p[1 - k] for p in pts if p[k] > b[k + 2] - .6]
        sp = lambda L: max(L) - min(L) if L else 0
        a, c = sp(lo), sp(hi)
        if abs(a - c) > .25 * max(a, c, 1e-6):
            vast = abs(poort[k] - b[k]) < abs(poort[k] - b[k + 2])
            return "in" if (a < c) == vast else "uit"
    n = " ".join(s["attrs"].values()).lower()
    if re.search(r"\bnaar\b|retour|cip-|ijswater ?-|kw ?-|\buit\b", n):
        return "uit"
    if re.search(r"\bvan\b|cip\+|ijswater ?\+|ww ?\+|\bin\b", n):
        return "in"
    return None


def bouw(pad: str, sheet: str, eigen_blokken: dict[str, str] | None = None) -> dict:
    """Volledige ruwe tekening: items, poorten, leidingen + context voor het herstel (y omlaag)."""
    R = lees_dxf(pad, eigen_blokken)
    _losse_symbolen(R)
    _dakjes(R)
    _lekbakken(R)
    _losse_septums(R)
    # het sproeisymbool binnen in een tank is hetzelfde blok als een slang
    tanks = [i for i in R["ins"] if i["bb"] and i["type"] in ("tank", "vat")]
    for i in R["ins"]:
        if i["blok"] == "FE0005" and i["bb"] and i["type"] == "slang":
            for t in tanks:
                if t["bb"][0] < i["bb"][0] and t["bb"][1] < i["bb"][1] and t["bb"][2] > i["bb"][2] and t["bb"][3] > i["bb"][3]:
                    i["type"], i["in_tank"] = "sproeier", t["h"]
    SYM = {s["h"]: s for s in R["ins"] if s["bb"] and s["type"] != "decor"}
    G = _graaf(R)
    bgeo = collections.defaultdict(list)
    for g in R["geom"]:
        if "h" in g:
            bgeo[g["h"]].append(g["pts"])
    SG = {h: unary_union([LineString(p) for p in v]) for h, v in bgeo.items() if h in SYM}
    vak = {h: box(s["bb"][0] - RAND, s["bb"][1] - RAND, s["bb"][2] + RAND, s["bb"][3] + RAND) for h, s in SYM.items() if not (s["type"] == "ontluchting" and s.get("in_tank"))}
    vak.update({h: box(*s["bodem"]) for h, s in SYM.items() if s.get("bodem")})  # leidingen lopen vaak achter een lekbak langs
    ids = list(vak)
    boom = STRtree([vak[i] for i in ids]) if ids else None
    F = nx.MultiGraph()
    poorten, pos = collections.defaultdict(list), {}

    def poort(h, p, med):
        for q in poorten[h]:
            if math.dist(q["xy"], p) < 1.0:
                return q["id"]
        i = f"{h}.{len(poorten[h])}"
        poorten[h].append({"id": i, "xy": p, "med": med})
        pos[i] = p
        return i

    def punt(p, h=None):
        i = f"{'I' + h if h else 'N'}:{round(p[0], 2)}_{round(p[1], 2)}"
        pos[i] = p
        return i
    for u, v, dd in G.edges(data=True):
        med, ln = dd["med"], LineString([u, v])
        L, iv = ln.length, []
        for k in (boom.query(ln) if boom else ()):
            h = ids[k]
            snede = vak[h].intersection(ln)
            if snede.is_empty or snede.length < 1e-6:
                continue
            eindin = vak[h].contains(Point(u)) or vak[h].contains(Point(v))
            if med == "signaal":  # een signaallijn loopt langs of over een symbool heen, tenzij hij er eindigt op iets met een signaal
                t = SYM[h]["type"]
                if not eindin or not (t in SIGNAAL_OP or S.cat(t) == "klep" and t != "monster"):
                    continue
            if SYM[h]["type"] in EINDROL or SYM[h].get("bodem"):
                if not eindin:
                    continue
            elif not eindin and h in SG and SG[h].distance(ln) > 0.3:
                continue
            a, b = ln.project(Point(snede.coords[0])), ln.project(Point(snede.coords[-1]))
            iv.append((min(a, b), max(a, b), h))
        iv.sort()
        houd, cur = [], -1.0
        for a, b, h in iv:
            if b > cur + 1e-6:
                houd.append((max(a, cur) if cur > 0 else a, b, h))
                cur = b
        vorig = punt(u, houd[0][2]) if houd and houd[0][0] <= 1e-6 else punt(u)
        for a, b, h in houd:
            if a > 1e-6:
                q = ln.interpolate(a)
                pi = poort(h, (q.x, q.y), med)
                if vorig != pi:
                    F.add_edge(vorig, pi, med=med)
                vorig = pi
            if b < L - 1e-6:
                q = ln.interpolate(b)
                pi = poort(h, (q.x, q.y), med)
                if vorig != pi:
                    F.add_edge(vorig, pi, med=med, intern=h)
                vorig = pi
            else:
                n2 = punt(v, h)
                if vorig != n2:
                    F.add_edge(vorig, n2, med=med, intern=h)
                vorig = n2
        if not houd or houd[-1][1] < L - 1e-6:
            n2 = punt(v)
            if vorig != n2:
                F.add_edge(vorig, n2, med=med)
    # poorten precies op het getekende symbool leggen in plaats van op de rand eromheen
    pos0 = dict(pos)
    for h, pl in poorten.items():
        b = SYM[h]["bb"]
        for q in pl:
            x, y = q["xy"]
            n = next((m for m in F[q["id"]] if any(not d.get("intern") for d in F[q["id"]][m].values()) and math.dist(pos0[m], (x, y)) > 1e-3), None)
            nu = (min(max(x, b[0]), b[2]), min(max(y, b[1]), b[3]))
            if n:
                l = math.dist(pos0[n], (x, y))
                dx, dy = (x - pos0[n][0]) / l, (y - pos0[n][1]) / l
                straal = LineString([(x - dx * .05, y - dy * .05), (x + dx * 12, y + dy * 12)])
                for doel in (SG.get(h), box(*b).exterior):
                    r = straal.intersection(doel) if doel is not None else None
                    if r is not None and not r.is_empty:
                        nu = min(((g.x, g.y) if g.geom_type == "Point" else min(g.coords, key=lambda c: math.dist(c[:2], (x, y)))[:2] for g in getattr(r, "geoms", [r])), key=lambda c: math.dist(c, (x, y)))
                        break
            q["op"] = pos[q["id"]] = nu
    # bolle kop bij het klephuis eronder zoeken
    kop: dict[str, list] = {}
    for a in R["ins"]:
        if a["blok"] in S.AANDRIJVING and a["bb"]:
            ax, ay = (a["bb"][0] + a["bb"][2]) / 2, (a["bb"][1] + a["bb"][3]) / 2
            best = min(((bbafst(s["bb"], a["bb"]), h) for h, s in SYM.items() if S.cat(s["type"]) == "klep"
                        and min(abs((s["bb"][0] + s["bb"][2]) / 2 - ax), abs((s["bb"][1] + s["bb"][3]) / 2 - ay)) < 1.6), default=(9, None))
            if best[0] < 3.5:
                kop[best[1]] = a["bb"]
    tag, tagbron, inst, bol2, over = _tags(R, SYM, {h for h, p in poorten.items() if p})

    # ---- onderdelen en poortnamen
    items, ports, pnaam = {}, [], {}
    sid = lambda h: f"{sheet}:{h}"
    flip = lambda b: [round(b[0], 2), round(-b[3], 2), round(b[2], 2), round(-b[1], 2)]
    for h, s in SYM.items():
        if s["type"] == "instrument":
            continue
        pl = poorten.get(h, [])
        if s["type"] == "onbekend" and not pl:
            continue
        if (tag.get(h) or "").startswith("MN"):  # de tag zegt dat het een monsternamepunt is
            if S.cat(s["type"]) == "klep" and s["type"] != "terugslag":
                s["type"] = "monster"
            elif s["blok"] == "HALVE VARIVENT":
                s["type"] = "monsterpunt"
        b, tel, pp = s["bb"], collections.Counter(), []
        for p in sorted(pl, key=lambda p: (-p["xy"][1], p["xy"][0])):
            x, y = p["xy"]
            z = zijde(b, x, y)
            if s["type"] == "mixproof":
                lx, ly = _lokaal(s, x, y)
                if ly < -2.4 and abs(lx) < 1.6:
                    z = "LEK"
                else:
                    z = f"{_richting(s, 0, 1 if ly > 1.25 else -1)}-{z}"
            elif S.cat(s["type"]) in ("verwijzing", "lekpunt"):
                z = "aansl"
            if p["med"] == "signaal" and S.cat(s["type"]) in ("klep", "hulpstuk"):
                z = "ACT"
            z = S.poortnaam(s["type"], z, p["med"])
            tel[z] += 1
            n = z if tel[z] == 1 else f"{z}{tel[z]}"
            pnaam[p["id"]] = (sid(h), n)
            pp.append({"item": sid(h), "naam": n, "x": round(p["op"][0], 2), "y": round(-p["op"][1], 2), "medium": p["med"], "vrij": 0})
        if s["type"] == "mixproof":  # altijd vier poorten, ook als er geen leiding op zit
            for ky, ly in ((1, 3.25), (-1, 0.0)):
                for sx in (-1, 1):
                    n = f"{_richting(s, 0, ky)}-{_richting(s, sx, 0)}"
                    if not tel[n]:
                        a = math.radians(s["rot"])
                        lx = sx * 2.5 * (-1 if s["spiegel"] else 1)
                        pp.append({"item": sid(h), "naam": n, "x": round(s["ins"][0] + lx * math.cos(a) - ly * math.sin(a), 2),
                                   "y": round(-(s["ins"][1] + lx * math.sin(a) + ly * math.cos(a)), 2), "medium": None, "vrij": 1})
        t = s["type"]
        if (tag.get(h) or "").startswith("CV") and t in ("zitting", "vlinder", "afsluiter_auto"):
            t = "regelklep"  # de tag zegt dat hij regelt
        if t == "zitting" and sum(p["medium"] != "signaal" for p in pp) > 2:
            t = "omschakel"
        it = {"id": sid(h), "sheet": sheet, "type": t, "tag": tag.get(h), "blok": s["blok"], "bb": flip(b), "rot": s["rot"],
              "attrs": {k: v for k, v in s["attrs"].items() if v and v.strip(" .")}, "opm": s.get("opm") or tagbron.get(h) or ""}
        if s.get("boven"):
            it["opm"] = "vangt lekkage op van " + ", ".join(sorted(tag.get(k) or "klep zonder tag" for k in s["boven"]))
        if s.get("in_tank"):
            it["hoort_bij"] = sid(s["in_tank"])
        if h in kop:
            it["kop"] = flip(kop[h])
        if t == "verwijzing":
            it["ref"] = parse_verwijzing(s["attrs"])
            it["ref"]["richting"] = _vlagrichting(s, [q for g in bgeo[h] for q in g], pl[0]["xy"] if pl else None)
        items[it["id"]] = it
        ports += pp
    # doorgang in symbool zoals getekend (ruststand omschakelklep)
    Pg = collections.defaultdict(nx.Graph)
    for u, v, dd in F.edges(data=True):
        if dd.get("intern"):
            Pg[sid(dd["intern"])].add_edge(u, v)
    door = {i: [sorted(pnaam[x][1] for x in c if x in pnaam) for c in nx.connected_components(g)] for i, g in Pg.items()}
    for i in inst:
        items[sid(i["h"])] = {"id": sid(i["h"]), "sheet": sheet, "type": "instrument", "tag": i["tag"], "blok": SYM[i["h"]]["blok"], "bb": flip(i["bb"]),
                              "rot": 0, "attrs": {}, "functies": i["functies"], "opm": ""}
    per = collections.defaultdict(list)
    for p in ports:
        per[p["item"]].append(p)
    for i, it in items.items():
        it["standen"] = S.standen(it["type"], per[i], door.get(i), it["blok"])
        if it["type"] == "roerwerk":
            tk = sorted((bbafst(o["bb"], it["bb"]), o["id"]) for o in items.values() if o["type"] in ("tank", "vat"))
            if tk and tk[0][0] < 40:
                it["hoort_bij"] = tk[0][1]

    # ---- leidingstukken tussen knooppunten
    H = nx.MultiGraph()
    H.add_edges_from((u, v, dd) for u, v, dd in F.edges(data=True) if not dd.get("intern"))
    eigenaar = {p["id"]: h for h, pl in poorten.items() for p in pl}
    grens = lambda n: n in eigenaar or H.degree(n) != 2 or n.startswith("I")
    conns, gehad, ends = [], set(), {}

    def eindpunt(n):
        if n in pnaam:
            return pnaam[n]
        if n in eigenaar:
            return sid(bol2.get(eigenaar[n], eigenaar[n])), "signaal"
        x, y = round(pos[n][0], 2), round(-pos[n][1], 2)
        t = "knoop" if H.degree(n) >= 2 else "eind"
        i = f"{sheet}:{'J' if t == 'knoop' else 'E'}{x}_{y}"
        ends[i] = {"id": i, "sheet": sheet, "type": t, "tag": None, "blok": "", "bb": [x, y, x, y], "rot": 0, "attrs": {}, "opm": "", "standen": {}}
        return i, ""

    def voeg(pad_, med):
        a, b = eindpunt(pad_[0]), eindpunt(pad_[-1])
        gm = [[round(pos[x][0], 2), round(-pos[x][1], 2)] for x in pad_]
        # herkenning op de plek in de DXF, zodat eerdere aanpassingen de leiding terugvinden
        sl = hashlib.md5(repr((a, b, S.laagsleutel(med), sorted((round(pos0[x][0], 2), round(-pos0[x][1], 2)) for x in pad_))).encode()).hexdigest()[:10]
        conns.append({"id": f"{sheet}:C{sl}", "sheet": sheet, "a": a[0], "ap": a[1], "b": b[0], "bp": b[1], "medium": med, "dir": 0, "dirbron": "", "geom": gm, "bron": "dxf", **({"mlaag": med} if med == "service" else {})})
    for n in list(H.nodes):
        if not grens(n):
            continue
        for _, m, k in list(H.edges(n, keys=True)):
            if (n, m, k) in gehad:
                continue
            pd, cur, nxt, key, md = [n], n, m, k, collections.Counter()
            while True:
                gehad |= {(cur, nxt, key), (nxt, cur, key)}
                md[H.get_edge_data(cur, nxt)[key]["med"]] += 1
                pd.append(nxt)
                if grens(nxt):
                    break
                nb = [(x, kk) for _, x, kk in H.edges(nxt, keys=True) if (nxt, x, kk) not in gehad]
                if not nb:
                    break
                cur, (nxt, key) = nxt, nb[0]
            voeg(pd, md.most_common(1)[0][0])
    items.update(ends)
    conns = list({c["id"]: c for c in conns}.values())
    # het stukje leiding binnen in een tank (naar de sproeibol) geeft geen aansluiting aan de buitenkant
    bol = {i: it["hoort_bij"] for i, it in items.items() if it["type"] == "sproeier" and it.get("hoort_bij")}
    conns = [c for c in conns if c["b"] != bol.get(c["a"], "") and c["a"] != bol.get(c["b"], "")]
    # een ontluchtingspijp is met twee wanden getekend: dat is samen één aansluiting op de tank, en geen CIP
    paar = collections.defaultdict(list)
    for c in conns:
        t = {items[c[e]]["type"]: e for e in "ab"}
        if "ontluchting" in t and (e := t.get("tank") or t.get("vat")):
            paar[(c[t["ontluchting"]], c[e])].append((c, t["ontluchting"], e))
    for (o, tk), l in paar.items():
        xs = [c["geom"][0][0] for c, _, _ in l]
        if len(l) != 2 or max(xs) - min(xs) > 6:
            continue
        c, eo, et = l[0]
        for q in ports:
            for ding, e in ((o, eo), (tk, et)):
                if q["item"] == ding and q["naam"] == c[e + "p"]:
                    q["naam"], q["medium"], q["x"] = "ONTL", "overig", round(sum(xs) / 2, 2)
        c.update({eo + "p": "ONTL", et + "p": "ONTL", "medium": "overig", "geom": [[round(sum(xs) / 2, 2), y] for _, y in c["geom"]]})
        conns.remove(l[1][0])
    vast = {(c[e], c[e + "p"]) for c in conns for e in "ab"}
    binnen = {i for i, it in items.items() if it["type"] in ("tank", "vat") or it.get("hoort_bij") and it["type"] == "sproeier"}
    ports = [q for q in ports if q["item"] not in binnen or (q["item"], q["naam"]) in vast]
    for i in binnen:
        nr = {q["naam"]: "CIP" + (str(n) if n > 1 else "") for n, q in enumerate(sorted((q for q in ports if q["item"] == i and q["naam"].startswith("CIP")), key=lambda q: q["x"]), 1)}
        for q in ports:
            if q["item"] == i:
                q["naam"] = nr.get(q["naam"], q["naam"])
        for c in conns:
            for e in "ab":
                if c[e] == i:
                    c[e + "p"] = nr.get(c[e + "p"], c[e + "p"])
        items[i]["standen"] = S.standen(items[i]["type"], [q for q in ports if q["item"] == i])

    # ---- stroomrichting uit pijlen, DN en leidingnummers uit tekst
    lijn = [(LineString(c["geom"]), c) for c in conns]
    lboom = STRtree([l for l, _ in lijn]) if lijn else None
    for s in R["ins"]:
        if not s["bb"] or not (s["blok"] in S.PIJLEN or "Pijl" in s["blok"]) or lboom is None:
            continue
        P = [q for g in bgeo[s["h"]] for q in g]
        if len(P) < 3:
            continue
        b = s["bb"]
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        w = b[k + 2] - b[k]
        sp = lambda L: max(L) - min(L) if L else 0
        d = 1 if sp([p[1 - k] for p in P if p[k] > b[k + 2] - w * .15]) < sp([p[1 - k] for p in P if p[k] < b[k] + w * .15]) else -1
        vec = (d, 0) if k == 0 else (0, -d)
        c_ = Point((b[0] + b[2]) / 2, -(b[1] + b[3]) / 2)
        for q in lboom.query(c_.buffer(1)):
            l, c = lijn[q]
            if l.distance(c_) < 1 and c["medium"] != "signaal":
                t = l.project(c_)
                p1, p2 = l.interpolate(max(t - .5, 0)), l.interpolate(min(t + .5, l.length))
                dot = (p2.x - p1.x) * vec[0] + (p2.y - p1.y) * vec[1]
                if abs(dot) > .5:
                    r = 1 if dot > 0 else -1
                    if c["dirbron"] == "pijl" and c["dir"] != r:
                        c["dir"] = 2  # pijlen beide kanten op
                    elif c["dir"] != 2:
                        c["dir"], c["dirbron"] = r, "pijl"
    for t in R["texts"]:
        dn, nr = re.search(r"DN\s?(\d+)", t["text"]), re.fullmatch(r"(PL|WW)\d{6}", t["text"])
        if not (dn or nr) or lboom is None:
            continue
        c_ = Point((t["bb"][0] + t["bb"][2]) / 2, -(t["bb"][1] + t["bb"][3]) / 2)
        best = min(((lijn[q][0].distance(c_), q) for q in lboom.query(c_.buffer(6)) if lijn[q][1]["medium"] != "signaal"), default=None)
        if best and best[0] < 6:
            lijn[best[1]][1].setdefault("dn" if dn else "lijnnr", "DN" + dn.group(1) if dn else t["text"])

    # ---- achtergrond voor het scherm
    kleur = collections.defaultdict(list)
    for g in R["geom"]:
        k = "sym" if "h" in g else "pijp" if g["laag"] in S.LAAG_MEDIUM else "lijn"
        kleur[k].append("M" + "L".join(f"{x:.1f} {-y:.1f}" for x, y in g["pts"]))
    alles = [p for g in R["geom"] for p in g["pts"]]
    ext = [min(p[0] for p in alles), -max(p[1] for p in alles), max(p[0] for p in alles), -min(p[1] for p in alles)] if alles else [0, 0, 100, 100]
    dom = [flip(i["bb"]) for i in R["ins"] if i["blok"] in S.AANDRIJVING and i["bb"]]
    klein = [[(x, -y) for x, y in g["pts"]] for g in R["geom"] if "h" in g or g["laag"] not in S.LAAG_MEDIUM]
    return {"sheet": sheet, "extent": [round(v, 1) for v in ext], "items": items, "ports": ports, "conns": conns,
            "tekens": {"paden": {k: "".join(v) for k, v in kleur.items()},
                       "teksten": [[round(t["ins"][0], 1), round(-t["ins"][1], 1), t["h"], t["rot"], t["text"]] for t in R["texts"] + R["opschrift"]]},
            "ctx": {"texts": [{"text": t["text"], "bb": flip(t["bb"]), "laag": t["laag"]} for t in R["texts"]], "aandrijving": dom, "flens": [flip(i["bb"]) for i in R["ins"] if i["blok"] in S.FLENS and i["bb"]], "klein": klein},
            "tags_over": [[a, x, -y] for a, x, y in over]}
