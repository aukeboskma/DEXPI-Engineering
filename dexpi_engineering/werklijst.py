"""Wat moet er nog gebeuren, met voorstellen erbij. Gebruikt door de editor en de AI."""
from __future__ import annotations

import collections
import math

from . import soorten as S
from .bewerken import NODE, midden
from .lezen import bbafst
from .project import Fout, Project


def richting_einde(p: Project, i: str):
    c = p.conns[next(iter(p.aan[i]))]
    g = c["geom"] if c["b"] == i else c["geom"][::-1]
    if len(g) < 2:
        return 0.0, 0.0, c
    (x0, y0), (x, y) = next((q for q in reversed(g[:-1]) if math.dist(q, g[-1]) > .02), g[0]), g[-1]
    l = math.dist((x0, y0), (x, y)) or 1
    return (x - x0) / l, (y - y0) / l, c


def kandidaten(p: Project, eind: str, n: int = 4, straal: float = 80.0) -> list[dict]:
    """waar zou dit open einde op kunnen aansluiten? beste eerst"""
    it = p.item(eind)
    if it["type"] not in ("eind", "grens") or not p.aan[it["id"]]:
        return []
    s, (x, y) = it["sheet"], midden(it)
    dx, dy, c = richting_einde(p, it["id"])
    uit = []

    def voeg(naar, px, py, tekst, straf):
        d = math.hypot(px - x, py - y)
        if d > straal:
            return
        cos = ((px - x) * dx + (py - y) * dy) / d if d > .5 else 1.0
        uit.append({"naar": naar, "x": round(px, 1), "y": round(py, 1), "afstand": round(d, 1), "tekst": tekst, "recht": cos > .995, "_s": d * (1 if cos > .995 else 2 if cos > .5 else 4) + straf})
    hier = {c["a"], c["b"]}
    for i in p.per_sheet[s]:
        o = p.items[i]
        if i in hier or bbafst(o["bb"], [x, y, x, y]) > straal:
            continue
        if o["type"] == "eind" and p.aan[i]:
            m = p.conns[next(iter(p.aan[i]))]["medium"]
            voeg({"item": i}, *midden(o), f"open einde ({S.MEDIA[m]})", 0 if m == c["medium"] else 25)
        elif o["type"] in S.TYPES or o["type"] == "verwijzing":
            vrij = [q for q in p.poortlijst(i) if q.get("vrij")]
            for q in vrij:
                voeg({"item": i, "poort": q["naam"]}, q["x"], q["y"], f"{p.label(i)}, vrije poort {q['naam']}", 0)
            if not vrij and S.cat(o["type"]) in ("apparaat", "hulpstuk") or o["type"] == "verwijzing" and not p.aan[i]:
                b = o["bb"]
                voeg({"item": i}, min(max(x, b[0]), b[2]), min(max(y, b[1]), b[3]), f"{p.label(i)}, nieuwe aansluiting", 6)
    from .project import lijnpunt
    for d, o in p.bij(s, x, y, 30):
        if o["id"] != c["id"] and o["medium"] != "signaal" and not hier & {o["a"], o["b"]}:
            _, _, px, py = lijnpunt(o["geom"], x, y)
            voeg({"leiding": o["id"], "x": round(px, 2), "y": round(py, 2)}, px, py, f"T-stuk op {S.MEDIA[o['medium']]}-leiding", 3 if o["medium"] == c["medium"] else 20)
    uit.sort(key=lambda k: k["_s"])
    for k in uit:
        k.pop("_s")
    return uit[:n]


def einden(p: Project, sheet: str | None = None) -> list[dict]:
    r = []
    for i in p.einden(sheet):
        if not p.aan[i["id"]]:
            continue
        c = p.conns[next(iter(p.aan[i["id"]]))]
        a = c["a"] if c["b"] == i["id"] else c["b"]
        x, y = midden(i)
        r.append({"id": i["id"], "sheet": i["sheet"], "x": x, "y": y, "medium": c["medium"], "van": volgend(p, i["id"])})
    return sorted(r, key=lambda e: (e["sheet"], round(e["y"] / 40), e["x"]))


def volgend(p: Project, eind: str) -> str:
    """eerste onderdeel aan de andere kant van dit open einde"""
    gezien, st = {eind}, [eind]
    for _ in range(200):
        if not st:
            break
        i = st.pop(0)
        for cid in p.aan[i]:
            c = p.conns[cid]
            j, q = (c["b"], c["bp"]) if c["a"] == i else (c["a"], c["ap"])
            if j in gezien:
                continue
            if p.items[j]["type"] not in NODE:
                return p.label(j) + (f".{q}" if q and q not in ("aansl", "signaal") else "")
            gezien.add(j)
            st.append(j)
    return ""


def vlaggen(p: Project, sheet: str | None = None) -> dict[str, dict]:
    """Per vlag naar een andere tekening of hij gekoppeld is, en zo niet: waarom niet en wat er het beste bij past."""
    from .herstel import _circuits, _woorden, kopieen
    alle = [i for i in p.items.values() if i["type"] == "verwijzing"]
    kopie, uit = kopieen(p), {}
    vast = {i["id"] for i in alle if any(not p.conns[c]["geom"] for c in p.aan[i["id"]])}
    ref = lambda i: i.get("ref") or {}
    med = lambda i: {p.conns[c]["medium"] for c in p.aan[i["id"]] if p.conns[c]["geom"]}
    for i in alle:
        if sheet and i["sheet"] != sheet:
            continue
        r, t = ref(i), ref(i).get("tekening")
        if i["id"] in vast:
            uit[i["id"]] = {"status": "gekoppeld", "tekst": ""}
            continue
        if i["id"] in kopie:
            uit[i["id"]] = {"status": "kopie", "tekst": "Dit schema staat dubbel op de tekening. Deze vlag hoort bij de oude kopie en telt niet mee."}
            continue
        if t and t not in p.sheets:
            uit[i["id"]] = {"status": "ontbreekt", "tekst": f"Tekening {t} is niet ingeladen. Zet je die erbij, dan wordt de koppeling vanzelf gezocht."}
            continue
        k, wc, wn = [], _circuits(r.get("naam")), _woorden(r.get("naam"))
        for o in alle:
            q = ref(o)
            if o["sheet"] == i["sheet"] or o["id"] in kopie:
                continue
            a = _woorden(q.get("naam"))
            punt = 4 * bool(r.get("code") and r["code"] == q.get("code")) + 2 * (o["sheet"] == t) + 2 * (q.get("tekening") == i["sheet"]) + 3 * bool(wc & _circuits(q.get("naam"))) + len(a & wn) / max(1, len(a | wn)) + (med(i) == med(o)) - (o["id"] in vast)
            if punt >= 4:
                k.append((-punt, o["id"]))
        uit[i["id"]] = {"status": "los" if t and t != i["sheet"] else "geen", "tekst": f"Verwijst naar {t}, maar daar is geen passende vlag gevonden." if t and t != i["sheet"] else "Op de vlag staat geen andere tekening.",
                        "kand": [{"item": o, "sheet": p.items[o]["sheet"], "naam": p.label(o)} for _, o in sorted(k)[:5]]}
    return uit


def controle(p: Project, sheet: str | None = None) -> list[dict]:
    """dingen die waarschijnlijk niet kloppen"""
    r = []
    src = [p.items[i] for i in (p.per_sheet[sheet] if sheet else p.items)]
    dub = collections.defaultdict(list)
    for i in p.items.values():
        if i.get("tag") and i["type"] in S.TYPES:
            dub[i["tag"]].append(i)

    def zet(i, soort, tekst):
        x, y = midden(i)
        r.append({"item": i["id"], "sheet": i["sheet"], "x": x, "y": y, "soort": soort, "tekst": tekst, "label": p.label(i["id"])})
    vl = vlaggen(p, sheet)
    for i in src:
        if i.get("gezien"):
            continue
        if i["type"] == "onbekend":
            zet(i, "Onbekend blok", f"CAD-blok '{i.get('blok')}' is niet herkend. Kies wat het is.")
        elif S.cat(i["type"]) == "klep":
            n = len({q for c in p.aan[i["id"]] if p.conns[c]["medium"] != "signaal" for q in ((p.conns[c]["ap"],) if p.conns[c]["a"] == i["id"] else (p.conns[c]["bp"],)) if q not in S.HULPPOORT})
            if n < 2:
                zet(i, "Klep niet compleet aangesloten", f"{S.naam(i['type'])}: {n} van minstens 2 poorten aangesloten.")
            elif i["type"] == "mixproof" and n < 3 or i["type"] not in ("mixproof", "omschakel", "monster", "zitting", "regelklep", "drukregelaar") and n > 2 or n > 4:
                zet(i, "Ongewoon aantal poorten", f"{S.naam(i['type'])} met {n} aansluitingen. Klopt de soort?")
            if i["type"] == "regelklep" and n and f"{i['id']}|ACT" not in p.ports:
                zet(i, "Regelklep zonder stuursignaal", "Er komt geen signaal op de bolle kop aan.")
            if not i.get("tag") and i["type"] in ("mixproof", "omschakel", "zitting", "vlinder", "regelklep") and n:
                zet(i, "Klep zonder tag", S.naam(i["type"]))
        if i["type"] == "instrument" and not i.get("meet") and not i.get("meet_xy") and not p.aan[i["id"]]:
            zet(i, "Sensor niet gekoppeld", f"{S.sensornaam(i.get('tag'), i.get('functies'))}. Wijs aan waar hij meet.")
        if i.get("tag") and len(dub.get(i["tag"], ())) > 1 and i["type"] in S.TYPES:
            zet(i, "Dubbele tag", f"{i['tag']} staat ook op " + ", ".join(o["sheet"] for o in dub[i["tag"]] if o["id"] != i["id"]))
        if i["type"] == "verwijzing" and vl[i["id"]]["status"] == "los":
            zet(i, "Verwijzing niet gekoppeld", vl[i["id"]]["tekst"])
    return sorted(r, key=lambda e: (e["soort"], e["sheet"], e["label"]))


def sensoren(p: Project, item: str) -> list[dict]:
    """sensoren die aan dit onderdeel meten"""
    s = p.items[item]["sheet"]
    return [{"item": i["id"], "naam": p.label(i["id"]), "wat": S.sensornaam(i.get("tag"), i.get("functies"))} for i in sorted((p.items[j] for j in p.per_sheet[s]), key=lambda i: (i.get("tag") or "~", i["id"])) if i.get("meet") == item]


def ontbrekend(p: Project) -> dict[str, int]:
    """tekeningen waarnaar verwezen wordt maar die niet geladen zijn"""
    return dict(collections.Counter(t for i in p.items.values() if i["type"] == "verwijzing" and (t := (i.get("ref") or {}).get("tekening")) and t not in p.sheets).most_common())


def telling(p: Project) -> dict[str, dict]:
    per = {s: {"open": 0, "nakijken": 0, "zeker": 0, "onderdelen": 0} for s in p.sheets}
    for i in p.items.values():
        if i["type"] == "eind":
            per[i["sheet"]]["open"] += 1
        elif i["type"] in S.TYPES:
            per[i["sheet"]]["onderdelen"] += 1
    for c in p.changes:
        if c["status"] == "nieuw" and c["sheet"] in per:
            per[c["sheet"]]["zeker" if c["wie"] == "auto" and c["zeker"] == "hoog" else "nakijken"] += 1
    return per


def route(p: Project, van: str, naar: str, medium: str | None = None) -> list[dict]:
    """kortste weg door leidingen en onderdelen, ook over tekeningen heen"""
    a, b = p.item(van)["id"], p.item(naar)["id"]
    if a == b:
        raise Fout("Begin en eind zijn hetzelfde.")
    voor, q = {a: None}, collections.deque([a])
    while q:
        i = q.popleft()
        if i == b:
            break
        if i != a and p.items[i]["type"] in ("afvoer", "tank", "vat", "lekbak"):
            continue
        for cid in sorted(p.aan[i]):
            c = p.conns[cid]
            if c["medium"] == "signaal" or medium and c["medium"] != medium:
                continue
            j = c["b"] if c["a"] == i else c["a"]
            if j not in voor:
                voor[j] = (i, cid)
                q.append(j)
    if b not in voor:
        raise Fout(f"Geen verbinding gevonden van {p.label(a)} naar {p.label(b)}.")
    r, i = [], b
    while i:
        it = p.items[i]
        if it["type"] not in NODE:
            r.append({"item": i, "naam": p.label(i), "soort": S.naam(it["type"]) if it["type"] in S.TYPES else it["type"], "tekening": it["sheet"], "via": voor[i][1] if voor[i] else None})
        i = voor[i][0] if voor[i] else None
    return r[::-1]
