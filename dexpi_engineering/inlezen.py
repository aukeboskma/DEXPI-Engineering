"""DXF's inladen: alle bestanden tegelijk, nieuwste revisie kiezen, lezen, herstellen en koppelen.

Eigen aanpassingen en die van de AI blijven bij een nieuwe revisie staan: ze worden opnieuw uitgevoerd op de nieuwe tekening.
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import os
import traceback
from pathlib import Path

from . import __version__, bewerken, herstel, lezen
from . import soorten as S
from .project import Fout, Project


def kies(paden) -> tuple[list[dict], list[dict]]:
    """per tekeningnummer de hoogste revisie; de rest wordt gemeld"""
    per: dict[str, list] = {}
    for q in paden:
        nr, titel, rev = lezen.tekeningnaam(str(q))
        per.setdefault(nr, []).append({"pad": str(q), "nr": nr, "titel": titel, "rev": rev, "naam": Path(q).name})
    goed, over = [], []
    for nr in sorted(per):
        l = sorted(per[nr], key=lambda b: (b["rev"], b["naam"]))
        goed.append(l[-1])
        over += [{**b, "reden": f"oudere revisie of dubbel; gebruikt is {l[-1]['naam']}"} for b in l[:-1]]
    return goed, over


def verwerk(b: dict, eigen: dict) -> dict:
    """één tekening lezen en herstellen (draait in een apart proces)"""
    try:
        M = lezen.bouw(b["pad"], b["nr"], eigen)
        for it in M["items"].values():  # tag vertelt wat het is als het blok dat niet doet
            soort = S.APP_TAGS.get(S.voorvoegsel(it.get("tag") or ""))
            if soort and it["type"] in ("apparaat", "onbekend") and it["type"] not in soort:
                it["type"] = soort[0]
        p = Project()
        kop = {"id": b["nr"], "titel": b["titel"], "rev": b["rev"], "bestand": b["naam"], "extent": M["extent"], "app": __version__, "ingelezen": dt.datetime.now().isoformat(timespec="minutes")}
        p.laad_sheet(kop, list(M["items"].values()), M["ports"], M["conns"], [], b"{}")
        kop["ruw_open"] = len(p.einden(b["nr"]))
        herstel.herstel_tekening(p, b["nr"], M["ctx"])
        kop["zaden"], kop["zaden_tank"] = herstel.mediumzaden(p, b["nr"], M["ctx"]["texts"])
        return {"kop": kop, "items": list(p.items.values()), "ports": list(p.ports.values()), "conns": list(p.conns.values()), "changes": p.changes,
                "tekens": json.dumps(M["tekens"], ensure_ascii=False, separators=(",", ":")).encode()}
    except Exception as e:  # één kapot bestand mag de rest niet tegenhouden
        return {"fout": f"{type(e).__name__}: {e}", "bestand": b["naam"], "detail": traceback.format_exc()}


def _overnemen(p: Project, r: dict) -> list[dict]:
    """resultaat in het project zetten en eerder werk aan deze tekening opnieuw uitvoeren; geeft terug wat niet meer paste"""
    s = r["kop"]["id"]
    merk = f'"{s}:'
    oud_auto = {(c["op"], c["titel"], json.dumps(c["plek"])): c["status"] for c in p.changes if c["wie"] == "auto" and c["sheet"] == s and c["status"] != "nieuw"}
    eigen = [c for c in p.changes if c["wie"] != "auto" and c["status"] not in ("terug", "vervallen") and (c["sheet"] == s or merk in json.dumps(c["params"]))]
    p.laad_sheet(r["kop"], r["items"], r["ports"], r["conns"], r["changes"], r["tekens"])
    for c in reversed([c for c in p.changes if c["wie"] == "auto" and c["sheet"] == s]):
        st = oud_auto.get((c["op"], c["titel"], json.dumps(c["plek"])))
        if st == "terug":
            try:
                p.terug(c)
            except Fout:
                pass
        elif st:
            p.status(c, st)
    p.vergeet({c["id"] for c in eigen})
    mis = []
    for c in eigen:
        try:
            n = bewerken.voer_uit(p, c["op"], c["params"], c["wie"], c["reden"])
            if c["status"] != p.op_change[n["id"]]["status"]:
                p.status(p.op_change[n["id"]], c["status"])
        except Fout as e:
            mis.append({"tekening": s, "wat": c["titel"], "wie": c["wie"], "reden": str(e)})
    return mis


def koppelen(p: Project) -> int:
    """verwijzingen tussen tekeningen (opnieuw) koppelen; eerder afgekeurde koppelingen blijven weg, goedgekeurde blijven goedgekeurd"""
    with p.slot:
        l = [c for c in p.changes if c["op"] == "tekening" and c["wie"] == "auto"]
        paren = {frozenset(c["params"]["paar"]) for c in l if c["status"] == "ok"}
        for i in [i for i, c in p.conns.items() if not c["geom"] and c["bron"] == "auto"]:
            p._pas_toe([("conns", i, None)])
        p.vergeet({c["id"] for c in l if c["status"] != "terug"})
        n = herstel.koppel_tekeningen(p)
        for c in p.changes:
            if c["op"] == "tekening" and c["wie"] == "auto" and c["status"] == "nieuw" and frozenset(c["params"]["paar"]) in paren:
                p.status(c, "ok")
        return n


def laad(p: Project, paden, meld=lambda **k: None) -> dict:
    """Alles in één keer. `meld` krijgt voortgang."""
    goed, over = kies(paden)
    uit = {"tekeningen": [], "overgeslagen": [{"naam": b["naam"], "reden": b["reden"]} for b in over], "mislukt": [], "niet_overgenomen": []}
    doen = []
    for b in goed:
        s = p.sheets.get(b["nr"])
        if s and s["rev"] > b["rev"]:
            uit["overgeslagen"].append({"naam": b["naam"], "reden": f"in het project zit al een nieuwere revisie ({s['bestand']})"})
        else:
            doen.append(b)
    eigen, klaar = p.eigen_blokken, 0
    meld(fase="lezen", klaar=0, totaal=len(doen), naam="")

    def neem(r, b):
        nonlocal klaar
        klaar += 1
        if "fout" in r:
            uit["mislukt"].append({"naam": r["bestand"], "reden": r["fout"], "detail": r["detail"]})
        else:
            uit["niet_overgenomen"] += _overnemen(p, r)
            uit["tekeningen"].append(b["nr"])
        meld(fase="lezen", klaar=klaar, totaal=len(doen), naam=b["nr"])
    n = min(len(doen), max(1, (os.cpu_count() or 2) - 1), 8)
    rest = list(doen)
    if n > 1:
        try:
            with cf.ProcessPoolExecutor(n) as ex:
                fs = {ex.submit(verwerk, b, eigen): b for b in doen}
                for f in cf.as_completed(fs):
                    r = f.result()
                    rest.remove(fs[f])
                    neem(r, fs[f])
        except (cf.process.BrokenProcessPool, OSError):
            pass  # bv. virusscanner blokkeert extra processen: de rest gewoon hier doen
    for b in rest:
        neem(verwerk(b, eigen), b)
    meld(fase="koppelen", klaar=klaar, totaal=len(doen), naam="")
    uit["gekoppeld"] = koppelen(p)
    herstel.afleiden(p)
    uit["tekeningen"].sort()
    uit["open_ruw"] = sum(p.sheets[s].get("ruw_open", 0) for s in uit["tekeningen"])
    uit["open"] = sum(len(p.einden(s)) for s in uit["tekeningen"])
    uit["reparaties"] = sum(1 for c in p.changes if c["wie"] == "auto" and (c["sheet"] in uit["tekeningen"]))
    p.zet_meta("laatste_import", json.dumps(uit, ensure_ascii=False))
    p.versie += 1
    return uit
