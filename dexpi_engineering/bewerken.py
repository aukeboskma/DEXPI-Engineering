"""Alle bewerkingen op het model. De editor, de AI en het automatisch herstel gebruiken precies dezelfde functies.

Functies met een _ ervoor werken binnen een lopende wijziging. `voer_uit` start zelf een wijziging,
legt die meteen vast en is de enige ingang voor de editor en de AI.
"""
from __future__ import annotations

import hashlib
import json
import math

from . import soorten as S
from .project import GEBRUIKER, Fout, Project, lijnpunt, pid

NODE = {"knoop", "eind", "grens"}
EINDSOORT = {"aftap": "Aftap / riool", "ontluchting": "Ontluchting", "blind": "Blindflens / dop", "slang": "Slang / losse koppeling",
             "buiten": "Naar ander systeem (niet getekend)", "tekenfout": "Tekenfout, geen echte leiding"}


# ---------------------------------------------------------------- bouwstenen
def midden(it):
    b = it["bb"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _node(p: Project, sheet: str, x: float, y: float, type_: str = "knoop") -> str:
    x, y = round(x, 2), round(y, 2)
    i = f"{sheet}:J{x}_{y}"
    if i in p.items:
        return i
    p.zet("items", {"id": i, "sheet": sheet, "type": type_, "tag": None, "blok": "", "bb": [x, y, x, y], "rot": 0, "attrs": {}, "opm": "", "standen": {}})
    return i


def _leiding(p: Project, a, ap, b, bp, medium, geom, bron, **extra) -> str:
    sa, sb = p.items[a]["sheet"], p.items[b]["sheet"]
    sheet = sa if sa == sb else ""
    geom = [[round(x, 2), round(y, 2)] for x, y in geom] if sheet else []
    if medium == "service":  # wat erin zit wordt afgeleid, zie herstel.media
        extra.setdefault("mlaag", medium)
    i = f"{sheet or 'X'}:C" + hashlib.md5(repr((a, ap, b, bp, S.laagsleutel(extra.get("mlaag") or medium), geom)).encode()).hexdigest()[:10]
    # een verplaatste leiding houdt zijn id: die mag hier niet overschreven worden
    while (o := p.conns.get(i)) and (o["a"], o["ap"], o["b"], o["bp"]) != (a, ap or "", b, bp or ""):
        i += "n"
    p.zet("conns", {"id": i, "sheet": sheet, "a": a, "ap": ap or "", "b": b, "bp": bp or "", "medium": medium, "dir": 0, "dirbron": "", "geom": geom, "bron": bron, **extra})
    return i


def _ruim(p: Project, i: str):
    """knooppunt bijwerken: los -> weg, één leiding -> open einde, meer -> knooppunt"""
    it = p.items.get(i)
    if not it or it["type"] not in ("knoop", "eind"):
        return
    n = sum(2 if p.conns[c]["a"] == p.conns[c]["b"] else 1 for c in p.aan[i])
    if n == 0:
        p.weg("items", i)
    elif (t := "eind" if n == 1 else "knoop") != it["type"]:
        p.pas("items", i, type=t)


def _splits(p: Project, cid: str, x: float, y: float) -> str:
    """leiding op een punt delen; geeft het knooppunt terug"""
    c = p.conns[cid]
    d, n, px, py = lijnpunt(c["geom"], x, y)
    g = c["geom"]
    for e, q in (("a", g[0]), ("b", g[-1])):
        if math.dist(q, (px, py)) < 0.3 and p.items[c[e]]["type"] in NODE:
            return c[e]
    k = _node(p, c["sheet"], px, py)
    ex = {f: c[f] for f in ("dn", "lijnnr", "mlaag", "mbron") if c.get(f)}
    p.weg("conns", cid)
    q = [round(px, 2), round(py, 2)]
    ga, gb = g[: n + 1] + [q], [q] + g[n + 1:]
    for a, ap, b, bp, gg in ((c["a"], c["ap"], k, "", ga), (k, "", c["b"], c["bp"], gb)):
        i = _leiding(p, a, ap, b, bp, c["medium"], _dun(gg), c["bron"], **ex)
        p.pas("conns", i, dir=c["dir"], dirbron=c["dirbron"])
    return k


def _dun(g):
    uit = [g[0]]
    for q in g[1:]:
        if math.dist(uit[-1], q) > 0.005:
            uit.append(q)
    return uit if len(uit) > 1 else [g[0], g[-1]]


def _herken_standen(p: Project, i: str):
    it = p.items[i]
    if it.get("standen_eigen"):
        return
    pl = p.poortlijst(i)
    t = it["type"]
    n = sum(1 for q in pl if q.get("medium") != "signaal" and q["naam"] not in S.HULPPOORT)
    if t == "zitting" and n > 2:
        t = "omschakel"
    elif t == "omschakel" and n <= 2 and not it.get("type_eigen"):
        t = "zitting"
    rust = [g for g in (it.get("standen") or {}).get("rust", []) if all(any(q["naam"] == x for q in pl) for x in g)]
    st = S.standen(t, pl, rust, it.get("blok", ""))
    if (t, st) != (it["type"], it.get("standen")):
        p.pas("items", i, type=t, standen=st)


def _vrije_naam(p: Project, i: str, basis: str) -> str:
    n, k = basis, 1
    while pid(i, n) in p.ports:
        k += 1
        n = f"{basis}{k}"
    return n


def _zijde(b, x, y):
    # y omlaag: kleinste y is boven
    d = {"L": abs(x - b[0]), "R": abs(x - b[2]), "B": abs(y - b[1]), "O": abs(y - b[3])}
    return min(d, key=d.get)


def _bezet(p: Project, i: str, naam: str) -> bool:
    return any((p.conns[c]["a"] == i and p.conns[c]["ap"] == naam) or (p.conns[c]["b"] == i and p.conns[c]["bp"] == naam) for c in p.aan[i])


def _poort(p: Project, i: str, x: float, y: float, medium: str | None, naam: str | None = None, nieuw: bool = False) -> str:
    """Poort om op aan te sluiten: de gevraagde, anders de dichtstbijzijnde vrije, anders een nieuwe."""
    it = p.items[i]
    if naam:
        if pid(i, naam) not in p.ports:
            raise Fout(f"{p.label(i)} heeft geen poort '{naam}'. Wel: {', '.join(q['naam'] for q in p.poortlijst(i)) or 'geen'}.")
    elif it["type"] == "instrument":
        return "signaal"
    else:
        vrij = [q for q in p.poortlijst(i) if not _bezet(p, i, q["naam"])]
        if vrij and not nieuw:
            naam = min(vrij, key=lambda q: math.hypot(q["x"] - x, q["y"] - y))["naam"]
    if naam:
        q = p.ports[pid(i, naam)]
        if q.get("vrij") or not q.get("medium"):
            p.pas("ports", pid(i, naam), vrij=0, medium=medium)
        return naam
    b = it["bb"]
    px, py = min(max(x, b[0]), b[2]), min(max(y, b[1]), b[3])
    z = "aansl" if it["type"] in ("verwijzing", "lekpunt") else _zijde(b, x, y)
    zijde = z
    z = S.poortnaam(it["type"], z, medium)
    if b[0] < px < b[2] and b[1] < py < b[3]:
        px, py = {"L": (b[0], py), "R": (b[2], py), "B": (px, b[1]), "O": (px, b[3])}.get(zijde, (px, py))
    naam = _vrije_naam(p, i, z)
    p.zet("ports", {"item": i, "naam": naam, "x": round(px, 2), "y": round(py, 2), "medium": medium, "vrij": 0})
    return naam


def _medium_van(p: Project, i: str) -> str | None:
    return next((p.conns[c].get("mlaag") or p.conns[c]["medium"] for c in p.aan[i]), None)


def _punt(p: Project, e: dict, ander: dict | None = None):
    """Aansluitpunt uit een verzoek: {'item':id,'poort':naam} of {'leiding':id,'x':,'y':}. Geeft (item, poort, x, y)."""
    if e.get("leiding"):
        if e["leiding"] not in p.conns:
            raise Fout("Die leiding bestaat niet (meer).")
        g = p.conns[e["leiding"]]["geom"]
        if not g:
            raise Fout("Op een koppeling tussen tekeningen kan geen T-stuk.")
        x, y = (e["x"], e["y"]) if e.get("x") is not None else g[len(g) // 2]
        k = _splits(p, e["leiding"], x, y)
        return k, "", *midden(p.items[k])
    it = p.item(str(e.get("item", "")))
    x, y = midden(it)
    if e.get("poort"):
        q = p.ports.get(pid(it["id"], e["poort"]))
        if not q:
            raise Fout(f"{p.label(it['id'])} heeft geen poort '{e['poort']}'. Wel: {', '.join(q['naam'] for q in p.poortlijst(it['id'])) or 'geen'}.")
        x, y = q["x"], q["y"]
    return it["id"], e.get("poort") or "", x, y


def _verbind(p: Project, a: dict, b: dict, medium: str | None = None, bron: str = "hand", nieuw_poort=False) -> str:
    ia, pa, xa, ya = _punt(p, a)
    ib, pb, xb, yb = _punt(p, b)
    if ia == ib and (pa == pb or not (pa and pb)):
        raise Fout("Dit is twee keer hetzelfde punt.")
    ta, tb = p.items[ia], p.items[ib]
    med = medium or next((m for m in (_medium_van(p, i) if p.items[i]["type"] in NODE else (p.ports.get(pid(i, q)) or {}).get("medium")
                                     for i, q in ((ia, pa), (ib, pb))) if m), None) or _medium_van(p, ia) or _medium_van(p, ib) or "product"
    ver = ta["sheet"] != tb["sheet"]
    if med == "signaal":
        for t in (ta, tb):
            if t["type"] in ("monster", "monsterpunt", "meethuis"):
                raise Fout(f"Een signaal kan niet op {p.label(t['id'])}. Kies een klep, sensor of pomp, of maak een T-stuk op een andere signaallijn.")
    if ver:  # koppeling tussen tekeningen: een vlag heeft één punt, dat mag vaker gebruikt worden
        pa = "aansl" if ta["type"] == "verwijzing" and pid(ia, "aansl") in p.ports else pa
        pb = "aansl" if tb["type"] == "verwijzing" and pid(ib, "aansl") in p.ports else pb
    # bij een onderdeel zonder gekozen poort: de poort het dichtst bij de andere kant
    if ta["type"] not in NODE:
        pa = _poort(p, ia, xb if ta["sheet"] == tb["sheet"] else xa, yb if ta["sheet"] == tb["sheet"] else ya, med, pa or None, nieuw_poort)
        if q := p.ports.get(pid(ia, pa)):
            xa, ya = q["x"], q["y"]
    if tb["type"] not in NODE:
        pb = _poort(p, ib, xa if ta["sheet"] == tb["sheet"] else xb, ya if ta["sheet"] == tb["sheet"] else yb, med, pb or None, nieuw_poort)
        if q := p.ports.get(pid(ib, pb)):
            xb, yb = q["x"], q["y"]
    for c in p.aan[ia]:
        d = p.conns[c]
        if {(d["a"], d["ap"]), (d["b"], d["bp"])} == {(ia, pa), (ib, pb)} and (math.hypot(xa - xb, ya - yb) < 0.5 or not d["geom"]):
            raise Fout("Deze twee punten zijn al met elkaar verbonden.")
    c = _leiding(p, ia, pa, ib, pb, med, [(xa, ya), (xb, yb)], bron)
    if ver:
        r = {"uit": 1, "in": -1}.get((ta.get("ref") or {}).get("richting"), 0) or {"uit": -1, "in": 1}.get((tb.get("ref") or {}).get("richting"), 0)
        if r:
            p.pas("conns", c, dir=r, dirbron="verwijzing")
    for i in (ia, ib):
        if p.items[i]["type"] == "grens":
            p.pas("items", i, type="knoop", opm="", eind=None)
        _ruim(p, i)
        if i in p.items and p.items[i]["type"] in S.TYPES:
            _herken_standen(p, i)
    return c


def _los(p: Project, cid: str):
    """leiding weghalen; wat eraan vast zat wordt netjes bijgewerkt"""
    c = p.conns[cid]
    p.weg("conns", cid)
    for i, q in ((c["a"], c["ap"]), (c["b"], c["bp"])):
        if p.items[i]["type"] in NODE:
            _ruim(p, i)
        elif pid(i, q) in p.ports and not _bezet(p, i, q):
            p.pas("ports", pid(i, q), vrij=1)


# ---------------------------------------------------------------- bewerkingen voor editor en AI
def _controle_type(t):
    if t not in S.TYPES:
        raise Fout(f"Onbekende soort '{t}'. Kies uit: {', '.join(S.TYPES)}.")


def _naam(p, e):
    """leesbare naam van een aansluitpunt, voor in het logboek"""
    from .werklijst import volgend
    if e.get("leiding") in p.conns:
        c = p.conns[e["leiding"]]
        i = c["a"]
    else:
        i = p.item(str(e.get("item", "")))["id"]
    if p.items[i]["type"] not in NODE:
        return p.label(i) + (f".{e['poort']}" if e.get("poort") else "") if not e.get("leiding") else f"leiding bij {p.label(i)}"
    return f"leiding van {volgend(p, i) or 'niets'}"


def op_verbind(p, van, naar, medium=None):
    if medium and medium not in S.MEDIA:
        raise Fout(f"Onbekend medium '{medium}'. Kies uit: {', '.join(S.MEDIA)}.")
    # een sensor naar een tank, meethuis of leiding trekken = koppelen, geen leiding
    for a, b in ((van, naar), (naar, van)):
        if a.get("item") and not a.get("leiding") and p.item(str(a["item"]))["type"] == "instrument":
            o = None if b.get("leiding") else p.item(str(b["item"]))
            if b.get("leiding") and p.conns.get(b["leiding"], {}).get("medium") != "signaal" or o and (S.cat(o["type"]) in ("apparaat", "hulpstuk") and o["type"] in S.TYPES):
                return op_koppel_sensor(p, a["item"], b)
    nm = _naam(p, van), _naam(p, naar)
    c = p.conns[_verbind(p, van, naar, medium)]
    t = [f"{p.label(c[e])}.{c[e + 'p']}" if p.items[c[e]]["type"] in S.TYPES else n for e, n in zip("ab", nm)]
    return f"Verbonden: {t[0]} met {t[1]}", c["a"], c["id"]


def op_verwijder_leiding(p, leiding):
    if leiding not in p.conns:
        raise Fout("Die leiding bestaat niet (meer).")
    c = p.conns[leiding]
    van, naar = (_naam(p, {"item": c[e]}).replace("leiding van ", "") for e in "ab")
    t = f"Leiding tussen {van} en {naar} verwijderd" if van != naar else f"Stukje leiding bij {van} verwijderd"
    plek = c["geom"][len(c["geom"]) // 2] if c["geom"] else None
    s = c["sheet"] or p.items[c["a"]]["sheet"]
    _los(p, leiding)
    return t, None, None, s, plek


def op_knip(p, leiding, x, y):
    if leiding not in p.conns or not p.conns[leiding]["geom"]:
        raise Fout("Hier is geen leiding om te knippen.")
    c = p.conns[leiding]
    k = _splits(p, leiding, x, y)
    if p.items[k]["type"] == "eind":
        raise Fout("Dit is al een open einde.")
    # één kant losmaken van het knooppunt
    los = leiding if leiding in p.aan[k] else sorted(p.aan[k])[0]
    d = p.conns[los]
    e = "a" if d["a"] == k else "b"
    n = f"{k}k"
    while n in p.items:
        n += "k"
    p.zet("items", {**p.items[k], "id": n, "type": "eind"})
    g = [list(q) for q in d["geom"]]
    p.pas("conns", los, **{e: n}, geom=g)
    _ruim(p, k)
    return "Leiding doorgeknipt", None, None, c["sheet"], [x, y]


def op_einde(p, eind, soort, tekst=""):
    it = p.item(eind)
    if it["type"] not in ("eind", "grens"):
        raise Fout("Dit is geen open einde.")
    if soort not in EINDSOORT:
        raise Fout(f"Onbekende soort einde '{soort}'. Kies uit: {', '.join(EINDSOORT)}.")
    p.pas("items", it["id"], type="grens", eind=soort, opm=tekst or EINDSOORT[soort])
    return f"Open einde is: {tekst or EINDSOORT[soort]}", it["id"], None


def op_heropen_einde(p, eind):
    it = p.item(eind)
    if it["type"] != "grens":
        raise Fout("Dit is geen afgesloten einde.")
    p.pas("items", it["id"], type="eind", eind=None, opm="")
    return "Einde weer opengezet", it["id"], None


def op_wijzig(p, item, tag=None, type=None, opm=None, alle_zelfde_blok=False):
    it = p.item(item)
    if it["type"] in NODE:
        raise Fout("Dit is een punt in een leiding, geen onderdeel.")
    wat = []
    if tag is not None and (tag.strip() or None) != it.get("tag"):
        t = tag.strip() or None
        dub = [i["id"] for i in p.items.values() if t and i.get("tag") == t and i["id"] != it["id"] and i["sheet"] == it["sheet"] and i["type"] != "verwijzing"]
        if dub:
            raise Fout(f"{t} bestaat al op deze tekening ({dub[0]}).")
        wat.append(f"tag {it.get('tag') or '–'} → {t or '–'}")
        p.pas("items", it["id"], tag=t)
    if type and type != it["type"]:
        _controle_type(type)
        doel = [it["id"]]
        if alle_zelfde_blok and it.get("blok"):
            doel = [i["id"] for i in p.items.values() if i.get("blok") == it["blok"] and i["type"] not in INTERN_VAST]
        for i in doel:
            oud = p.items[i]["type"]
            p.pas("items", i, type=type, type_eigen=1, standen_eigen=0, standen={})
            if type == "mixproof" and oud != "mixproof":
                _vier_poorten(p, i)
            _herken_standen(p, i)
        wat.append(f"soort → {S.naam(type)}" + (f" voor alle {len(doel)} blokken {it['blok']}" if len(doel) > 1 else ""))
    if opm is not None and opm != it.get("opm"):
        p.pas("items", it["id"], opm=opm)
        wat.append("opmerking aangepast")
    if not wat:
        raise Fout("Er is niets veranderd.")
    return f"{p.label(it['id'])}: " + ", ".join(wat), it["id"], None


INTERN_VAST = NODE | {"instrument", "verwijzing", "lekpunt"}


def _vier_poorten(p, i):
    """bestaande poorten verdelen over boven- en onderhuis en aanvullen tot vier"""
    b = p.items[i]["bb"]
    my = (b[1] + b[3]) / 2
    vol = set()
    for q in list(p.poortlijst(i)):
        if q["naam"] in S.HULPPOORT or q.get("medium") == "signaal":
            continue
        n = f"{'B' if q['y'] < my else 'O'}-{'L' if q['x'] < (b[0] + b[2]) / 2 else 'R'}"
        if n not in vol:
            _hernoem(p, i, q["naam"], n)
            vol.add(n)
    for n in S.TYPES["mixproof"][3]:
        if n not in vol:
            p.zet("ports", {"item": i, "naam": n, "x": b[0] if n[2] == "L" else b[2], "y": round(b[1] + (b[3] - b[1]) * (.25 if n[0] == "B" else .75), 2), "medium": None, "vrij": 1})


def _hernoem(p, i, oud, nieuw):
    if oud == nieuw:
        return
    q = p.ports[pid(i, oud)]
    p.weg("ports", pid(i, oud))
    p.zet("ports", {**q, "naam": nieuw})
    for c in sorted(p.aan[i]):
        d = p.conns[c]
        v = {}
        if d["a"] == i and d["ap"] == oud:
            v["ap"] = nieuw
        if d["b"] == i and d["bp"] == oud:
            v["bp"] = nieuw
        if v:
            p.pas("conns", c, **v)
    st = p.items[i].get("standen") or {}
    p.pas("items", i, standen={k: [[nieuw if x == oud else x for x in g] for g in gs] for k, gs in st.items()})


def op_nieuw_onderdeel(p, sheet, type, x, y, b=5.0, h=5.0, tag=None):
    if sheet not in p.sheets:
        raise Fout(f"Tekening '{sheet}' bestaat niet.")
    _controle_type(type)
    if tag and any(i.get("tag") == tag and i["sheet"] == sheet for i in p.items.values()):
        raise Fout(f"{tag} bestaat al op deze tekening.")
    n = 1 + max([int(i.split(":N")[1]) for i in p.per_sheet[sheet] if ":N" in i and i.split(":N")[1].isdigit()] or [0])
    i = f"{sheet}:N{n}"
    bb = [round(x - b / 2, 2), round(y - h / 2, 2), round(x + b / 2, 2), round(y + h / 2, 2)]
    p.zet("items", {"id": i, "sheet": sheet, "type": type, "type_eigen": 1, "tag": tag or None, "blok": "", "bb": bb, "rot": 0, "attrs": {}, "opm": "", "standen": {}, "eigen": 1})
    n = _sluit_aan(p, i)
    if type == "mixproof":
        _vier_poorten(p, i)
    _herken_standen(p, i)
    return f"{S.naam(type)} {tag or ''} toegevoegd".replace("  ", " ") + (f", {n} leiding(en) aangesloten" if n else ""), i, None


def _sluit_aan(p, i, marge=1.5) -> int:
    """leidingen die door het vak lopen erop aansluiten, open einden bij de rand ook"""
    it = p.items[i]
    s, b = it["sheet"], it["bb"]
    n = 0
    kand = {c["id"] for d, c in p.bij(s, *midden(it), math.hypot(b[2] - b[0], b[3] - b[1]) / 2 + marge) if c["medium"] != "signaal"}
    inn = lambda q, m=0.0: b[0] - m <= q[0] <= b[2] + m and b[1] - m <= q[1] <= b[3] + m
    for cid in sorted(kand):
        c = p.conns.get(cid)
        if not c or i in (c["a"], c["b"]):
            continue
        ks = []
        for (ax, ay), (bx, by) in zip(c["geom"], c["geom"][1:]):
            for as_, w0, w1, lo, hi in ((0, b[0], b[2], b[1], b[3]), (1, b[1], b[3], b[0], b[2])):
                p0, p1 = (ax, bx) if as_ == 0 else (ay, by)
                q0, q1 = (ay, by) if as_ == 0 else (ax, bx)
                for w in (w0, w1):
                    if abs(p1 - p0) > 1e-6 and min(p0, p1) - 1e-6 <= w <= max(p0, p1) + 1e-6:
                        t = (w - p0) / (p1 - p0)
                        o = q0 + t * (q1 - q0)
                        if lo - 1e-6 <= o <= hi + 1e-6:
                            ks.append((w, o) if as_ == 0 else (o, w))
        ks = [k for n_, k in enumerate(ks) if all(math.dist(k, m) > .3 for m in ks[:n_])]
        if not ks:
            if all(inn(q) for q in c["geom"]) and all(p.items[c[e]]["type"] in NODE for e in "ab"):
                _los(p, cid)  # stukje dat helemaal in het onderdeel ligt
            continue
        nodes = []
        for k in ks:
            d, z = min(((lijnpunt(p.conns[j]["geom"], *k)[0], j) for d_, cc in p.bij(s, *k, .5) for j in (cc["id"],) if cc["medium"] == c["medium"]), default=(9, None))
            if z:
                nodes.append(_splits(p, z, *k))
        for k in sorted(set(nodes)):
            for j in sorted(p.aan[k]):
                d = p.conns[j]
                gm = d["geom"][len(d["geom"]) // 2 - 1], d["geom"][len(d["geom"]) // 2]
                m = ((gm[0][0] + gm[1][0]) / 2, (gm[0][1] + gm[1][1]) / 2)
                if inn(m) and all(inn(q, .05) for q in d["geom"]) and all(p.items[d[e]]["type"] in NODE for e in "ab"):
                    p.weg("conns", j)
                    for e in "ab":
                        if d[e] not in nodes:
                            _ruim(p, d[e])
        for k in sorted(set(nodes)):
            for j in sorted(p.aan[k]):
                d = p.conns[j]
                e = "a" if d["a"] == k else "b"
                kx, ky = midden(p.items[k])
                naam = _poort(p, i, kx, ky, d["medium"], nieuw=True)
                p.pas("conns", j, **{e: i, e + "p": naam})
                n += 1
            _ruim(p, k)
    for e in sorted(p.einden(s), key=lambda e: e["id"]):
        x, y = midden(e)
        if inn((x, y), marge) and p.aan[e["id"]]:
            j = next(iter(p.aan[e["id"]]))
            d = p.conns[j]
            if i in (d["a"], d["b"]):
                continue
            k = "a" if d["a"] == e["id"] else "b"
            naam = _poort(p, i, x, y, d["medium"], nieuw=True)
            p.pas("conns", j, **{k: i, k + "p": naam})
            p.weg("items", e["id"])
            n += 1
    return n


def op_verwijder_onderdeel(p, item, doorverbinden=False):
    it = p.item(item)
    if it["type"] in NODE:
        raise Fout("Een knooppunt verdwijnt vanzelf als je de leidingen weghaalt.")
    i, lab = it["id"], p.label(it["id"])
    s, plek = it["sheet"], list(midden(it))
    los = []
    for c in sorted(p.aan[i]):
        d = p.conns[c]
        if not d["geom"] or d["medium"] == "signaal":
            _los(p, c)
            continue
        for e in "ab":
            if p.conns.get(c, d)[e] == i:
                d = p.conns[c]
                q = d["geom"][0] if e == "a" else d["geom"][-1]
                k = _node(p, s, *q, "eind")
                p.pas("conns", c, **{e: k, e + "p": ""})
                los.append(k)
    for q in list(p.poorten[i]):
        p.weg("ports", q)
    for j in sorted(p.per_sheet[s]):  # sensoren die hieraan meten weer losmaken
        if p.items[j].get("meet") == i:
            p.pas("items", j, meet=None)
    p.weg("items", i)
    for k in los:
        _ruim(p, k)
    if doorverbinden:
        if len(los) != 2:
            raise Fout(f"Doorverbinden kan alleen als er precies 2 leidingen aan zitten (nu {len(los)}).")
        _verbind(p, {"item": los[0]}, {"item": los[1]})
    return f"{lab} verwijderd" + (" en leiding doorverbonden" if doorverbinden else ""), None, None, s, plek


def op_poort_toevoegen(p, item, naam=None, x=None, y=None):
    it = p.item(item)
    if it["type"] not in S.TYPES:
        raise Fout("Hier kan geen poort op.")
    b = it["bb"]
    x, y = (b[2], (b[1] + b[3]) / 2) if x is None else (x, y)
    naam = (naam or "").strip() or _vrije_naam(p, it["id"], _zijde(b, x, y))
    if pid(it["id"], naam) in p.ports:
        raise Fout(f"Poort '{naam}' bestaat al.")
    p.zet("ports", {"item": it["id"], "naam": naam, "x": round(x, 2), "y": round(y, 2), "medium": None, "vrij": 1})
    _herken_standen(p, it["id"])
    return f"{p.label(it['id'])}: poort {naam} toegevoegd", it["id"], None


def op_poort_hernoemen(p, item, oud, nieuw):
    it = p.item(item)
    nieuw = nieuw.strip()
    if pid(it["id"], oud) not in p.ports:
        raise Fout(f"Poort '{oud}' bestaat niet.")
    if not nieuw or pid(it["id"], nieuw) in p.ports:
        raise Fout(f"Poort '{nieuw}' bestaat al of is leeg.")
    _hernoem(p, it["id"], oud, nieuw)
    return f"{p.label(it['id'])}: poort {oud} heet nu {nieuw}", it["id"], None


def op_poort_verwijderen(p, item, naam):
    it = p.item(item)
    if pid(it["id"], naam) not in p.ports:
        raise Fout(f"Poort '{naam}' bestaat niet.")
    if _bezet(p, it["id"], naam):
        raise Fout(f"Op poort {naam} zit nog een leiding. Verplaats of verwijder die eerst.")
    p.weg("ports", pid(it["id"], naam))
    st = {k: [g2 for g in gs if len(g2 := [x for x in g if x != naam]) > 1] for k, gs in (p.items[it["id"]].get("standen") or {}).items()}
    p.pas("items", it["id"], standen=st)
    _herken_standen(p, it["id"])
    return f"{p.label(it['id'])}: poort {naam} verwijderd", it["id"], None


def op_poort_verplaatsen(p, item, naam, x, y):
    it = p.item(item)
    q = pid(it["id"], naam)
    if q not in p.ports:
        raise Fout(f"Poort '{naam}' bestaat niet.")
    p.pas("ports", q, x=round(x, 2), y=round(y, 2))
    return f"{p.label(it['id'])}: poort {naam} verplaatst", it["id"], None


def op_aansluiting_verplaatsen(p, leiding, kant, naar):
    """uiteinde van een leiding op een andere poort of ander onderdeel zetten"""
    if leiding not in p.conns:
        raise Fout("Die leiding bestaat niet (meer).")
    if kant not in ("a", "b"):
        raise Fout("kant moet 'a' of 'b' zijn.")
    c = p.conns[leiding]
    oud, op_ = c[kant], c[kant + "p"]
    if naar.get("leiding") == leiding:
        raise Fout("Een leiding kan niet op zichzelf aansluiten.")
    i, q, x, y = _punt(p, naar)
    it = p.items[i]
    g = [list(z) for z in c["geom"]]
    if it["type"] not in NODE:
        w = g[0 if kant == "a" else -1] if g else (x, y)
        q = _poort(p, i, *w, c["medium"], q or None)
        x, y = p.ports[pid(i, q)]["x"], p.ports[pid(i, q)]["y"]
    if g and it["sheet"] == c["sheet"]:
        g = [[x, y]] + g if kant == "a" else g + [[x, y]]
    p.pas("conns", leiding, **{kant: i, kant + "p": q, "geom": _dun(g) if g else g})
    if p.items[oud]["type"] in NODE:
        _ruim(p, oud)
    else:
        if pid(oud, op_) in p.ports and not _bezet(p, oud, op_):
            p.pas("ports", pid(oud, op_), vrij=1)
        _herken_standen(p, oud)
    if it["type"] in S.TYPES:
        _herken_standen(p, i)
    elif it["type"] == "grens":
        p.pas("items", i, type="knoop", opm="", eind=None)
    _ruim(p, i)
    return f"Leiding verplaatst van {p.label(oud) if oud in p.items and p.items[oud]['type'] not in NODE else 'los punt'}{'.' + op_ if op_ else ''} naar {p.label(i)}{'.' + q if q else ''}", i, leiding


def op_standen(p, item, standen, alle_zelfde_soort=False):
    it = p.item(item)
    if not isinstance(standen, dict) or not all(isinstance(g, list) and all(isinstance(x, list) for x in g) for g in standen.values()):
        raise Fout("standen moet zijn: {'naam van stand': [['poort','poort'], ...]}")
    namen = {q["naam"] for q in p.poortlijst(it["id"])}
    vreemd = {x for gs in standen.values() for g in gs for x in g} - namen
    if vreemd:
        raise Fout(f"Onbekende poort(en): {', '.join(sorted(vreemd))}. Wel: {', '.join(sorted(namen))}.")
    doel = [it["id"]]
    if alle_zelfde_soort:
        doel = [i["id"] for i in p.items.values() if i["type"] == it["type"] and i.get("blok") == it.get("blok") and {q["naam"] for q in p.poortlijst(i["id"])} == namen]
    for i in doel:
        p.pas("items", i, standen=standen, standen_eigen=1)
    return f"{p.label(it['id'])}: standen aangepast" + (f" (ook bij {len(doel) - 1} gelijke)" if len(doel) > 1 else ""), it["id"], None


def _streng(p, cid):
    """alle leidingstukken tot aan het volgende onderdeel of T-stuk"""
    uit, st = {cid: 1}, [(cid, 1)]
    while st:
        c, r = st.pop()
        for e in "ab":
            i = p.conns[c][e]
            if p.items[i]["type"] == "knoop" and len(p.aan[i]) == 2:
                for d in p.aan[i]:
                    if d not in uit:
                        # zelfde looprichting houden
                        r2 = r if (p.conns[d]["a"] == i) == (e == "b") else -r
                        uit[d] = r2
                        st.append((d, r2))
    return uit


def op_leiding(p, leiding, medium=None, richting=None, dn=None, lijnnr=None):
    if leiding not in p.conns:
        raise Fout("Die leiding bestaat niet (meer).")
    st = _streng(p, leiding)
    wat = []
    if medium:
        if medium not in S.MEDIA:
            raise Fout(f"Onbekend medium '{medium}'. Kies uit: {', '.join(S.MEDIA)}.")
        wat.append(f"medium {S.MEDIA[medium]}")
    if richting is not None:
        if richting not in (0, 1, -1, 2):
            raise Fout("richting: 1 = a naar b, -1 = b naar a, 2 = beide kanten op, 0 = onbekend.")
        wat.append("richting " + {0: "onbekend", 1: "gezet", -1: "omgedraaid", 2: "beide kanten"}[richting])
    if dn is not None:
        wat.append(f"DN {dn or '–'}")
    if lijnnr is not None:
        wat.append(f"leidingnummer {lijnnr or '–'}")
    if not wat:
        raise Fout("Er is niets veranderd.")
    for c, r in st.items():
        v = {}
        if medium:
            v.update(medium=medium, mlaag=medium if medium == "service" else None, mbron="hand" if medium != "service" else None)
        if richting is not None:
            v.update(dir=richting * r if abs(richting) == 1 else richting, dirbron="hand" if richting else "")
        if dn is not None:
            v["dn"] = dn or None
        if lijnnr is not None:
            v["lijnnr"] = lijnnr or None
        p.pas("conns", c, **v)
    c = p.conns[leiding]
    return "Leiding: " + ", ".join(wat), None, leiding, c["sheet"], c["geom"][0] if c["geom"] else None


def op_koppel_sensor(p, sensor, naar=None):
    """vastleggen waar een sensor meet: aan een onderdeel, op een punt van een leiding, of nergens (naar=None)"""
    it = p.item(sensor)
    if it["type"] != "instrument":
        raise Fout(f"{p.label(it['id'])} is geen sensor of instrument.")
    lab, x, y = p.label(it["id"]), *midden(it)
    if not naar:
        if not it.get("meet") and not it.get("meet_xy"):
            raise Fout(f"{lab} is nog niet gekoppeld.")
        p.pas("items", it["id"], meet=None, meet_xy=None)
        return f"{lab} losgekoppeld", it["id"], None
    if naar.get("leiding"):
        c = p.conns.get(naar["leiding"])
        if not c or not c["geom"] or c["sheet"] != it["sheet"]:
            raise Fout("Die leiding bestaat niet op deze tekening.")
        if c["medium"] == "signaal":
            raise Fout("Dat is een signaallijn, geen leiding.")
        _, _, qx, qy = lijnpunt(c["geom"], naar.get("x", x), naar.get("y", y))
        p.pas("items", it["id"], meet=None, meet_xy=[round(qx, 2), round(qy, 2)])
        return f"{lab} gekoppeld aan {S.MEDIA[c['medium']]}-leiding", it["id"], None
    o = p.item(str(naar.get("item", "")))
    if o["sheet"] != it["sheet"]:
        raise Fout("Sensor en onderdeel moeten op dezelfde tekening staan.")
    if o["type"] not in S.TYPES:
        if o["type"] in NODE and p.aan[o["id"]]:
            p.pas("items", it["id"], meet=None, meet_xy=[round(v, 2) for v in midden(o)])
            return f"{lab} gekoppeld aan leiding", it["id"], None
        raise Fout("Kies een onderdeel of een leiding.")
    p.pas("items", it["id"], meet=o["id"], meet_xy=None)
    return f"{lab} gekoppeld aan {p.label(o['id'])}", it["id"], None


OPS = {"koppel_sensor": op_koppel_sensor, "verbind": op_verbind, "verwijder_leiding": op_verwijder_leiding, "knip": op_knip, "einde": op_einde, "heropen_einde": op_heropen_einde,
       "wijzig": op_wijzig, "nieuw_onderdeel": op_nieuw_onderdeel, "verwijder_onderdeel": op_verwijder_onderdeel, "poort_toevoegen": op_poort_toevoegen,
       "poort_hernoemen": op_poort_hernoemen, "poort_verwijderen": op_poort_verwijderen, "poort_verplaatsen": op_poort_verplaatsen,
       "aansluiting_verplaatsen": op_aansluiting_verplaatsen, "standen": op_standen, "leiding": op_leiding}


def voer_uit(p: Project, op: str, params: dict, wie: str, reden: str = "") -> dict:
    """Eén bewerking uitvoeren en meteen definitief opslaan."""
    if op not in OPS:
        raise Fout(f"Onbekende bewerking '{op}'.")
    with p.slot:
        try:
            with p.wijziging(wie, op, reden=reden, params=params) as c:
                r = OPS[op](p, **params)
                titel, item, leiding = r[:3]
                c["titel"] = titel
                if len(r) > 3:
                    c["sheet"], c["plek"] = r[3], list(r[4]) if r[4] else None
                elif item and item in p.items:
                    c["sheet"], c["plek"] = p.items[item]["sheet"], list(midden(p.items[item]))
                elif leiding and leiding in p.conns:
                    d = p.conns[leiding]
                    c["sheet"], c["plek"] = d["sheet"], d["geom"][0] if d["geom"] else None
        except TypeError as e:
            raise Fout(f"Verkeerde of ontbrekende gegevens voor '{op}': {e}") from e
        if not c["id"]:
            raise Fout("Er is niets veranderd.")
        if wie == GEBRUIKER:
            p.acties.append(("w", c["id"]))
            p.herdoe.clear()
        if op == "wijzig" and params.get("alle_zelfde_blok") and params.get("type"):
            it = p.item(params["item"])
            if it.get("blok"):
                p.zet_meta("blokken", json.dumps({**p.eigen_blokken, it["blok"]: params["type"]}))
        return {**c, "item": item if item in p.items else None, "leiding": leiding if leiding in p.conns else None}


def terugdraaien(p: Project, cid: int, wie: str = GEBRUIKER) -> dict:
    """één wijziging uit het logboek terugdraaien (van wie dan ook)"""
    with p.slot:
        c = p.op_change.get(cid)
        if not c:
            raise Fout(f"Wijziging #{cid} bestaat niet.")
        p.terug(c)
        if wie == GEBRUIKER:
            p.acties.append(("t", cid))
            p.herdoe.clear()
        return c


def _stap(p: Project, van: list, naar: list, leeg: str) -> dict:
    with p.slot:
        while van and van[-1][1] not in p.op_change:
            van.pop()
        if not van:
            raise Fout(leeg)
        soort, cid = van[-1]
        c = p.op_change[cid]
        (p.terug if soort == "w" else p.opnieuw)(c)
        van.pop()
        naar.append(("t" if soort == "w" else "w", cid))
        return c


def ongedaan(p: Project) -> dict:
    """laatste stap van de gebruiker terug"""
    return _stap(p, p.acties, p.herdoe, "Er is niets om ongedaan te maken.")


def opnieuw(p: Project) -> dict:
    return _stap(p, p.herdoe, p.acties, "Er is niets om opnieuw te doen.")
