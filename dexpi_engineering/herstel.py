"""Automatisch herstel: open einden zelf oplossen en bij elke reparatie vastleggen wat, waarom en hoe zeker.

Volgorde: van zeker naar minder zeker. Elke reparatie is een gewone wijziging (wie='auto') en dus los terug te draaien.
"""
from __future__ import annotations

import collections
import heapq
import math
import re

from shapely.geometry import LineString, box
from shapely.strtree import STRtree

from . import soorten as S
from .bewerken import NODE, op_koppel_sensor, _herken_standen, _leiding, _los, _node, _poort, _ruim, _sluit_aan, _splits, midden
from .lezen import bbafst
from .project import Project, lijnpunt

REDEN = {
    "onderbreking": "Leiding onderbroken getekend", "hoek": "Hoek sluit net niet aan", "t_stuk": "T-stuk sluit net niet aan",
    "onderdeel": "Leiding stopt net voor een onderdeel", "medium": "Leiding gaat over in ander medium", "apparaat": "Rechthoek herkend als apparaat",
    "sensor": "Sensor gekoppeld", "monster": "Monsternamepunt aangesloten", "dop": "Einde is een dop", "tekst": "Leiding eindigt bij een tekst", "afvoer": "Leiding eindigt boven een afvoer", "lek": "Lekleiding van mixproof-klep", "stuur": "Stuurleiding naar aandrijving",
    "dubbel": "Dubbel getekend stukje weggehaald", "tekening": "Tekeningen aan elkaar gekoppeld", "extern": "Verwijst naar tekening die niet geladen is", "legenda": "Los lijntje weggehaald",
}


class Herstel:
    def __init__(self, p: Project, sheet: str, ctx: dict):
        self.p, self.s, self.ctx = p, sheet, ctx
        self.symb = [i for i in (p.items[i] for i in p.per_sheet[sheet]) if i["type"] not in NODE]
        self.sbox = [box(*i["bb"]) for i in self.symb]
        self.sboom = STRtree(self.sbox) if self.sbox else None

    # ---------------- hulpjes
    def doe(self, soort, titel, zeker, reden, plek):
        return self.p.wijziging("auto", soort, titel=titel, reden=reden, zeker=zeker, sheet=self.s, plek=[round(plek[0], 1), round(plek[1], 1)])

    def eind(self, i):
        """(x, y, uitwaartse richting, leiding) van een open einde"""
        c = self.p.conns[next(iter(self.p.aan[i]))]
        g = c["geom"] if c["b"] == i else c["geom"][::-1]
        x, y = g[-1]
        for q in reversed(g[:-1]):
            l = math.dist(q, (x, y))
            if l > 0.02:
                return x, y, ((x - q[0]) / l, (y - q[1]) / l), c
        return x, y, (0.0, 0.0), c

    def einden(self, signaal=False):
        for e in sorted(self.p.einden(self.s), key=lambda i: i["id"]):
            if e["id"] in self.p.items and self.p.items[e["id"]]["type"] == "eind" and self.p.aan[e["id"]]:
                x, y, d, c = self.eind(e["id"])
                if signaal or c["medium"] != "signaal":
                    yield e["id"], x, y, d, c

    def elk(self, signaal=False):
        """als einden(), maar steeds met de actuele stand: eerdere reparaties in dezelfde ronde tellen mee"""
        for i in [e[0] for e in self.einden(signaal)]:
            if self.p.items.get(i, {}).get("type") == "eind" and self.p.aan[i]:
                yield (i, *self.eind(i))

    def in_symbool(self, x, y):
        q = box(x - .01, y - .01, x + .01, y + .01)
        return any(self.sbox[k].intersects(q) for k in self.sboom.query(q)) if self.sboom else False

    def kruist(self, a, b, niet):
        """wat ligt er in het gat? 'kruising', 'langs' of None"""
        l = math.dist(a, b)
        gat = LineString([a, b])
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        langs = None
        for _, c in self.p.bij(self.s, *m, l / 2 + 1):
            if c["id"] in niet:
                continue
            ls = LineString(c["geom"])
            if ls.crosses(gat):
                return "kruising"
            if ls.distance(gat) < 0.2:
                langs = "langs"
        return langs

    # ---------------- reparaties
    def onderbrekingen(self, maxl, streng, ander_medium=False):
        """twee open einden recht tegenover elkaar"""
        E = {i: (x, y, d, c) for i, x, y, d, c in self.einden(signaal=True) if d != (0.0, 0.0)}
        rooster = collections.defaultdict(list)
        for i, (x, y, _, _) in E.items():
            rooster[(round(x / maxl), round(y / maxl))].append(i)
        kand = []
        for i, (x, y, d, c) in E.items():
            gx, gy = round(x / maxl), round(y / maxl)
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    for j in rooster[(gx + a, gy + b)]:
                        if j <= i:
                            continue
                        x2, y2, d2, c2 = E[j]
                        l = math.hypot(x2 - x, y2 - y)
                        if not 1e-3 < l <= maxl or c["id"] == c2["id"] or (c["medium"] != c2["medium"]) != ander_medium or ander_medium and "signaal" in (c["medium"], c2["medium"]):
                            continue
                        if not self.recht(x, y, d, x2, y2) or d[0] * d2[0] + d[1] * d2[1] > -.999:
                            continue
                        kand.append((l, i, j))
        for l, i, j in sorted(kand):
            if any(self.p.items.get(k, {}).get("type") != "eind" for k in (i, j)):
                continue
            (x, y, d, c), (x2, y2, _, c2) = E[i], E[j]
            m = ((x + x2) / 2, (y + y2) / 2)
            # een signaal loopt over een meethuis of leidingdeel heen; andere leidingen niet
            if self.in_symbool(*m) and c["medium"] != "signaal":
                continue
            niet = self.p.aan[i] | self.p.aan[j]
            wat = self.kruist((x, y), (x2, y2), niet)
            tekst = any(bbafst(t["bb"], [min(x, x2), min(y, y2), max(x, x2), max(y, y2)]) < .5 for t in self.ctx["texts"])
            klein = not tekst and l <= 15 and self.klein_ertussen((x, y), (x2, y2))
            if c["medium"] == "signaal" and l <= 12 and self.in_symbool(*m):
                wat = "symbool"
            if ander_medium:
                if not (l <= 4 or wat == "kruising" or tekst):
                    continue
                zeker = "middel" if l <= 12 else "laag"
            elif streng:
                if not (l <= 4 or (wat and l <= 12) or (wat == "kruising" and l <= 25) or ((tekst or klein) and l <= 25)):
                    continue
                zeker = "hoog" if l <= 4 or wat in ("kruising", "symbool") or (klein and l <= 8) else "middel"
            else:
                zeker = "laag"
            rd = ("er kruist een andere leiding" if wat == "kruising" else "de lijn loopt over een symbool heen" if wat == "symbool" else "er staat tekst in de onderbreking" if tekst else "er staat een klein symbool tussen" if klein
                  else "er loopt een leiding langs" if wat else "zelfde lijn, zelfde medium, niets ertussen")
            if ander_medium:
                rd += f". Let op: aan de ene kant is het {S.MEDIA[c['medium']]}, aan de andere kant {S.MEDIA[c2['medium']]}"
            with self.doe("onderbreking", f"Onderbreking van {l:.1f} mm gedicht" + (" (ander medium)" if ander_medium else ""), zeker, f"Beide einden liggen in elkaars verlengde; {rd}.", m):
                _leiding(self.p, i, "", j, "", c["medium"], [(x, y), (x2, y2)], "auto")
                _ruim(self.p, i)
                _ruim(self.p, j)

    @staticmethod
    def recht(x, y, d, x2, y2):
        """ligt punt 2 recht voor dit einde? kleine tekenfout opzij mag"""
        voor, opzij = (x2 - x) * d[0] + (y2 - y) * d[1], abs((x2 - x) * d[1] - (y2 - y) * d[0])
        return voor > 0 and opzij <= max(.045 * voor, .7 if voor >= 3 else 0)

    def haaks(self):
        """een einde wijst recht naar een ander einde dat haaks staat: een hoek die over een andere leiding heen gaat"""
        E = {i: (x, y, d, c) for i, x, y, d, c in self.einden(signaal=True) if d != (0.0, 0.0)}
        kand = []
        for i, (x, y, d, c) in E.items():
            for j, (x2, y2, d2, c2) in E.items():
                l = math.hypot(x2 - x, y2 - y)
                if i != j and 1e-3 < l <= 12 and c["id"] != c2["id"] and c["medium"] == c2["medium"] and self.recht(x, y, d, x2, y2) and abs(d[0] * d2[0] + d[1] * d2[1]) < .1:
                    kand.append((l, i, j))
        for l, i, j in sorted(kand):
            if any(self.p.items.get(k, {}).get("type") != "eind" for k in (i, j)):
                continue
            (x, y, _, c), (x2, y2, _, _) = E[i], E[j]
            m = ((x + x2) / 2, (y + y2) / 2)
            if self.in_symbool(*m):
                continue
            wat = self.kruist((x, y), (x2, y2), self.p.aan[i] | self.p.aan[j])
            with self.doe("hoek", f"Hoek doorgetrokken ({l:.1f} mm)", "hoog" if wat == "kruising" and l <= 6 or l <= 1 else "middel",
                          "Dit einde wijst recht naar een ander einde met hetzelfde medium" + (", over een andere leiding heen." if wat == "kruising" else "."), m):
                _leiding(self.p, i, "", j, "", c["medium"], [(x, y), (x2, y2)], "auto")
                _ruim(self.p, i)
                _ruim(self.p, j)

    def doppen(self):
        """dwarsstreepje vlak voor het einde = dop of blindflens"""
        st = []
        for g in self.ctx["klein"]:
            for a, b in zip(g, g[1:]):
                if 1.2 < math.dist(a, b) < 8:
                    st.append((a, b))
        if not st:
            return
        boom = STRtree([LineString(q) for q in st])
        for i, x, y, d, c in self.elk():
            if d == (0.0, 0.0):
                continue
            for k in boom.query(box(x - 2, y - 2, x + 2, y + 2)):
                (ax, ay), (bx, by) = st[k]
                l = math.dist((ax, ay), (bx, by))
                mx, my = (ax + bx) / 2 - x, (ay + by) / 2 - y
                if abs((bx - ax) * d[0] + (by - ay) * d[1]) < .05 * l and -.6 < mx * d[0] + my * d[1] < 1.6 and abs(mx * d[1] - my * d[0]) < .4 and not self.in_symbool(x, y):
                    with self.doe("dop", "Einde is een dop", "middel", "Er staat een dwarsstreep op het einde van de leiding.", (x, y)):
                        self.p.pas("items", i, type="grens", eind="blind", opm="Blindflens / dop")
                    break

    def t_vooruit(self):
        """een einde wijst recht naar een leiding met hetzelfde medium, met hooguit andere leidingen ertussen"""
        for i, x, y, d, c in self.elk(signaal=True):
            if d == (0.0, 0.0):
                continue
            ver = 5 if c["medium"] == "signaal" else 12
            straal = LineString([(x, y), (x + d[0] * ver, y + d[1] * ver)])
            best = None
            for _, o in self.p.bij(self.s, x + d[0] * 6, y + d[1] * 6, 6.5, c["medium"]):
                if o["id"] in self.p.aan[i] or {o["a"], o["b"]} & {c["a"], c["b"]}:
                    continue
                q = straal.intersection(LineString(o["geom"]))
                if not q.is_empty:
                    q = q if q.geom_type == "Point" else q.representative_point()
                    l = math.hypot(q.x - x, q.y - y)
                    if best is None or l < best[0]:
                        best = (l, q.x, q.y, o["id"])
            if not best or best[0] < .01 or self.in_symbool((x + best[1]) / 2, (y + best[2]) / 2):
                continue
            l, qx, qy, o = best
            kr = self.kruist((x, y), (x + d[0] * (l - .1), y + d[1] * (l - .1)), self.p.aan[i] | {o}) == "kruising"
            with self.doe("t_stuk", f"T-stuk doorgetrokken ({l:.1f} mm)", "middel" if l <= 8 else "laag", "De leiding wijst recht naar een leiding met hetzelfde medium" + (", over een andere leiding heen." if kr else "."), (x, y)):
                k = _splits(self.p, o, qx, qy)
                _leiding(self.p, i, "", k, "", c["medium"], [(x, y), midden(self.p.items[k])], "auto")
                if self.p.items[k]["type"] == "grens":
                    self.p.pas("items", k, type="knoop")
                _ruim(self.p, i)
                _ruim(self.p, k)

    def klein_ertussen(self, a, b):
        if not hasattr(self, "_kb"):
            self._kl = [LineString(g) for g in self.ctx["klein"] if len(g) > 1]
            self._kb = STRtree(self._kl) if self._kl else None
        gat = LineString([a, b]).buffer(.5)
        return bool(self._kb) and any(self._kl[k].intersects(gat) for k in self._kb.query(gat))

    def hoeken(self):
        E = [(i, x, y, c) for i, x, y, _, c in self.einden(signaal=True)]
        for n, (i, x, y, c) in enumerate(E):
            if self.p.items.get(i, {}).get("type") != "eind":
                continue
            best = min(((math.hypot(x2 - x, y2 - y), j, x2, y2) for j, x2, y2, c2 in E[n + 1:] if abs(x2 - x) < 4.5 and abs(y2 - y) < 4.5 and c2["medium"] == c["medium"]
                        and c2["id"] != c["id"] and self.p.items.get(j, {}).get("type") == "eind"), default=None)
            if best and best[0] < (1.5 if c["medium"] == "signaal" else 4.5) and not self.in_symbool((x + best[2]) / 2, (y + best[3]) / 2):
                with self.doe("hoek", f"Hoek dichtgemaakt ({best[0]:.1f} mm)", "hoog" if best[0] < 1.5 else "middel", "Twee leidingen met hetzelfde medium eindigen bijna op hetzelfde punt.", (x, y)):
                    _leiding(self.p, i, "", best[1], "", c["medium"], [(x, y), best[2:]], "auto")
                    _ruim(self.p, i)
                    _ruim(self.p, best[1])

    def t_stukken(self, r, ander_medium):
        for i, x, y, d, c in self.elk(signaal=not ander_medium):
            if self.p.items.get(i, {}).get("type") != "eind":
                continue
            for dist, o in self.p.bij(self.s, x, y, r):
                if o["id"] in self.p.aan[i] or ander_medium and o["medium"] == "signaal" or (o["medium"] != c["medium"]) != ander_medium:
                    continue
                if ander_medium:
                    m = ("medium", f"Aangesloten op {S.MEDIA[o['medium']]}-leiding", "hoog" if dist < .3 else "middel", f"Deze {S.MEDIA[c['medium']]}-leiding stopt op een leiding met ander medium (afstand {dist:.1f} mm).")
                else:
                    m = ("t_stuk", "T-stuk aangesloten", "hoog", f"De leiding stopt {dist:.2f} mm van een leiding met hetzelfde medium.")
                with self.doe(*m, (x, y)):
                    k = _splits(self.p, o["id"], x, y)
                    kx, ky = midden(self.p.items[k])
                    if k != i:
                        if i in self.p.items:
                            _leiding(self.p, i, "", k, "", c["medium"], [(x, y), (kx, ky)], "auto")
                        _ruim(self.p, i)
                        if self.p.items[k]["type"] == "grens":
                            self.p.pas("items", k, type="knoop")
                        _ruim(self.p, k)
                break

    def _naar_onderdeel(self, i, it, x, y, c, naam=None):
        p = self.p
        if naam:
            q = f"{it['id']}|{naam}"
            if q not in p.ports:
                b = S.vak(it)  # poort op het object zelf, de lijn loopt door tot daar
                px, py = min(max(x, b[0]), b[2]), min(max(y, b[1]), b[3])
                p.zet("ports", {"item": it["id"], "naam": naam, "x": round(px, 2), "y": round(py, 2), "medium": c["medium"], "vrij": 0})
        else:
            naam = _poort(p, it["id"], x, y, c["medium"])
        e = "a" if c["a"] == i else "b"
        g = [list(z) for z in c["geom"]]
        q = p.ports.get(f"{it['id']}|{naam}")
        if q and math.hypot(q["x"] - x, q["y"] - y) > .01:
            g = [[q["x"], q["y"]]] + g if e == "a" else g + [[q["x"], q["y"]]]
        p.pas("conns", c["id"], **{e: it["id"], e + "p": naam, "geom": g})
        p.weg("items", i)
        if it["type"] in S.TYPES:
            _herken_standen(p, it["id"])

    def tekenafspraken(self):
        """stuurleidingen, lekleidingen, afvoeren en tekst bij een leidingeinde"""
        klep = [i for i in self.symb if S.cat(i["type"]) == "klep" and i["type"] != "monster"]
        mix = [i for i in klep if i["type"] == "mixproof"]
        afv = [i for i in self.symb if i["type"] == "afvoer"]
        bol = [i for i in self.symb if i["type"] == "instrument"]
        for i, x, y, d, c in self.elk(signaal=True):
            q = [x, y, x, y]
            if any(bbafst(b, q) < 2 for b in self.ctx["aandrijving"]):
                v = min(((bbafst(k["bb"], q), k["id"]) for k in klep), default=(99, None))
                if v[0] < 10:
                    with self.doe("stuur", f"Stuurleiding op {self.p.label(v[1])} aangesloten", "hoog", "Het einde ligt bij de aandrijving van deze klep.", q):
                        self._naar_onderdeel(i, self.p.items[v[1]], x, y, c, "ACT")
                    continue
            v = min(((bbafst(k["bb"], q), k["id"]) for k in bol), default=(99, None))
            if v[0] < 2.5:
                with self.doe("stuur", f"Aangesloten op instrument {self.p.label(v[1])}", "hoog", "De lijn eindigt tegen het instrument.", q):
                    self._naar_onderdeel(i, self.p.items[v[1]], x, y, c, "signaal")
                continue
            if c["medium"] == "signaal":
                # stuurlijn die bij het symbool of de tag van een regelklep stopt
                vrij = [k for k in klep if f"{k['id']}|ACT" not in self.p.ports and c["a"] != k["id"] != c["b"]]
                tg = {t["text"] for t in self.ctx["texts"] if bbafst(t["bb"], q) < 7}
                v = min(((bbafst(k["bb"], q), k["id"]) for k in vrij if (k["type"] == "regelklep" and bbafst(k["bb"], q) < 12) or (k.get("tag") in tg and bbafst(k["bb"], q) < 25)), default=None)
                if v:
                    with self.doe("stuur", f"Stuurleiding op {self.p.label(v[1])} aangesloten", "middel", f"De stuurlijn stopt {v[0]:.1f} mm van deze klep, bij de tag.", q):
                        self._naar_onderdeel(i, self.p.items[v[1]], x, y, c, "ACT")
                continue
            m = min(((bbafst(k["bb"], q), k["id"]) for k in mix if k["bb"][0] - 12 < x < k["bb"][2] + 12 and k["bb"][3] - .5 < y < k["bb"][3] + 14), default=None)
            lek = next((n for n in ("LEK", "LEK2") if m and f"{m[1]}|{n}" not in self.p.ports), None)
            if lek:
                with self.doe("lek", f"Lekleiding van {self.p.label(m[1])}", "hoog", "De leiding begint net onder een mixproof-klep: dat is de lekuitloop.", q):
                    self._naar_onderdeel(i, self.p.items[m[1]], x, y, c, lek)
                continue
            v = min(((bbafst(k["bb"], q), k["id"]) for k in afv), default=(99, None))
            if v[0] < 5:
                with self.doe("afvoer", "Aangesloten op afvoer", "hoog", f"De leiding eindigt {v[0]:.1f} mm boven een afvoer.", q):
                    self._naar_onderdeel(i, self.p.items[v[1]], x, y, c, "IN")

    def monstername(self):
        """septum aansluiten op leiding, leidinghuis of tank waar het naartoe wijst; monsterkraan op de afvoer eronder"""
        p = self.p
        for it in [i for i in self.symb if i["type"] == "monsterpunt" and not p.aan[i["id"]]]:
            b = it["bb"]
            cx, cy = midden(it)
            kant = [((b[0], cy), (-1, 0)), ((b[2], cy), (1, 0))] if b[2] - b[0] >= b[3] - b[1] else [((cx, b[1]), (0, -1)), ((cx, b[3]), (0, 1))]
            # staat er een flens aan één kant, dan is dat de aansluitkant
            fl = [k for k in kant if any(bbafst(f, [*k[0], *k[0]]) < 3 for f in self.ctx.get("flens", []))]
            kant = fl if len(fl) == 1 else kant
            kand = []
            for (x, y), (dx, dy) in kant:
                straal = LineString([(x - dx * .5, y - dy * .5), (x + dx * 9, y + dy * 9)])
                for o in self.symb:
                    if o["type"] in ("meethuis", "tank", "vat", "wisselaar", "apparaat", "membraan") and straal.intersects(box(*o["bb"])):
                        kand.append((straal.project(straal.intersection(box(*o["bb"])).representative_point()) if bbafst(o["bb"], [x, y, x, y]) == 0 else bbafst(o["bb"], [x, y, x, y]), 1, o["id"], x, y))
                for _, c in p.bij(self.s, x + dx * 4.5, y + dy * 4.5, 5):
                    q = straal.intersection(LineString(c["geom"]))
                    if c["medium"] != "signaal" and not q.is_empty:
                        q = q.representative_point()
                        kand.append((math.hypot(q.x - x, q.y - y), 0, c["id"], x, y, q.x, q.y))
            if not kand:
                continue
            k = min(kand)
            wat = "leiding" if not k[1] else p.label(k[2])
            with self.doe("monster", f"Monsternamepunt {it.get('tag') or ''} aangesloten op {wat}".replace("  ", " "), "hoog" if k[0] <= 6 else "middel", f"Het punt wijst recht naar deze {'leiding' if not k[1] else 'aansluiting'} ({k[0]:.1f} mm).", (k[3], k[4])):
                if k[1]:
                    o = p.items[k[2]]
                    med = next((p.conns[c]["medium"] for c in sorted(p.aan[k[2]]) if o["type"] == "meethuis" and p.conns[c]["medium"] != "signaal"), "product")
                    naar, pn = k[2], _poort(p, k[2], k[3], k[4], med, nieuw=True)
                    q = p.ports[f"{k[2]}|{pn}"]
                    ex, ey = q["x"], q["y"]
                else:
                    med, naar, pn = p.conns[k[2]]["medium"], _splits(p, k[2], k[5], k[6]), ""
                    ex, ey = midden(p.items[naar])
                p.zet("ports", {"item": it["id"], "naam": "M", "x": round(k[3], 2), "y": round(k[4], 2), "medium": med, "vrij": 0})
                _leiding(p, it["id"], "M", naar, pn, med, [(k[3], k[4]), (ex, ey)], "auto")
                _ruim(p, naar)
        for it in [i for i in self.symb if i["type"] == "monster" and p.aan[i["id"]] and f"{i['id']}|P" not in p.ports]:
            b = it["bb"]
            t = min(((bbafst(o["bb"], b), o["id"]) for o in self.symb if o["type"] in ("tank", "vat", "meethuis")), default=(9, ""))
            if t[0] <= 3:
                o = p.items[t[1]]["bb"]
                y = b[1] + min(2.5, (b[3] - b[1]) / 2)
                x, x2 = (b[0], o[2]) if abs(b[0] - o[2]) < abs(b[2] - o[0]) else (b[2], o[0])
                with self.doe("monster", f"{p.label(it['id'])} aangesloten op {p.label(t[1])}", "middel", f"De monsterkraan zit {t[0]:.1f} mm naast dit onderdeel.", (x, y)):
                    pn = _poort(p, t[1], x2, y, "product", nieuw=True)
                    q = p.ports[f"{t[1]}|{pn}"]
                    p.zet("ports", {"item": it["id"], "naam": "P", "x": round(x, 2), "y": round(y, 2), "medium": "product", "vrij": 0})
                    _leiding(p, it["id"], "P", t[1], pn, "product", [(x, y), (q["x"], q["y"])], "auto")
                    _herken_standen(p, it["id"])
        for it in [i for i in self.symb if i["type"] == "monster" and p.aan[i["id"]] and f"{i['id']}|UIT" not in p.ports]:
            b = it["bb"]
            a = min(((abs(o["bb"][1] - b[3]), o["id"]) for o in self.symb if o["type"] == "afvoer" and not p.aan[o["id"]] and -2.5 < o["bb"][1] - b[3] < 4
                     and min(b[2], o["bb"][2]) - max(b[0], o["bb"][0]) > 1), default=None)
            if a:
                o = p.items[a[1]]
                x, y = (max(b[0], o["bb"][0]) + min(b[2], o["bb"][2])) / 2, b[3]
                with self.doe("monster", f"Uitloop van {p.label(it['id'])} op afvoer aangesloten", "hoog", "De afvoer staat direct onder de monsterkraan.", (x, y)):
                    for i, n, yy in ((it["id"], "UIT", y), (a[1], "IN", o["bb"][1])):
                        p.zet("ports", {"item": i, "naam": n, "x": round(x, 2), "y": round(yy, 2), "medium": "product", "vrij": 0})
                    _leiding(p, it["id"], "UIT", a[1], "IN", "product", [(x, y), (x, o["bb"][1])], "auto")
                    _herken_standen(p, it["id"])

    def teksten(self):
        for i, x, y, d, c in self.elk(signaal=True):
            t = min(((bbafst(t["bb"], [x, y, x, y]), t["text"]) for t in self.ctx["texts"] if bbafst(t["bb"], [x, y, x, y]) < 3), default=None)
            if not t or S.TAG_LOS.fullmatch(t[1]) or re.match(r"DN\s?\d", t[1]) or t[1] in ("NO", "NC") or t[1].lower() == "septum" or not re.search(r"[A-Za-z]{2}|A\+", t[1]):
                continue
            nm = "Perslucht A+" if t[1] == "A+" else " ".join(t[1].split())
            with self.doe("tekst", f"Einde is: {nm[:50]}", "middel", "Er staat een omschrijving bij het einde van de leiding.", (x, y)):
                self.p.pas("items", i, type="grens", eind="buiten", opm=nm)

    def bij_onderdeel(self):
        """leiding stopt net voor een onderdeel"""
        doel = [i for i in self.symb if i["type"] in S.TYPES or i["type"] == "verwijzing"]
        for i, x, y, d, c in self.elk():
            if i not in self.p.items:
                continue
            q = [x, y, x, y]
            best = None
            for it in doel:
                a = bbafst(it["bb"], q)
                if a > 20:
                    continue
                b = it["bb"]
                # ligt het onderdeel in het verlengde?
                recht = a > .01 and (b[0] - .5 <= x + d[0] * (a + .6) <= b[2] + .5 and b[1] - .5 <= y + d[1] * (a + .6) <= b[3] + .5)
                if (it["type"] in ("centrifuge", "tankwagen") and (recht or a <= 6)) or a <= 3 or (recht and a <= (14 if it["type"] == "afvoer" else 10)):
                    sc = (0 if recht else 4) + a
                    if best is None or sc < best[0]:
                        best = (sc, a, recht, it["id"])
            if best:
                _, a, recht, j = best
                it = self.p.items[j]
                if self.p.items[c["a"] if c["b"] == i else c["b"]]["id"] == j:
                    continue  # andere kant zit er al op
                with self.doe("onderdeel", f"Aangesloten op {self.p.label(j)}", "hoog" if recht and a <= 3 else "middel" if a <= 3 or recht and (a <= 6 or it["type"] == "afvoer") else "laag",
                              f"De leiding stopt {a:.1f} mm voor dit onderdeel" + (" en wijst er recht naartoe." if recht else "."), (x, y)):
                    self._naar_onderdeel(i, it, x, y, c)

    def rechthoeken(self):
        """rechthoek waar open leidingen op eindigen = apparaat dat niet als blok getekend is (RO-sectie, demper, tank...)"""
        H, V = collections.defaultdict(list), collections.defaultdict(list)
        for g in self.ctx["klein"]:
            for (ax, ay), (bx, by) in zip(g, g[1:]):
                if abs(ay - by) < .05 and abs(ax - bx) > 3:
                    H[(round(min(ax, bx) * 2), round(max(ax, bx) * 2))].append(ay)
                elif abs(ax - bx) < .05 and abs(ay - by) > 3:
                    V[round(ax * 2)].append((min(ay, by), max(ay, by)))
        ends = [(i, x, y) for i, x, y, _, _ in self.einden()]
        if not ends:
            return
        zijkant = lambda x, a, b: any(v0 <= a + .6 and v1 >= b - .6 for k in (x - 1, x, x + 1) for v0, v1 in V.get(k, ()))
        kand = []
        for (x0, x1), ys in H.items():
            ys = sorted(set(round(y, 1) for y in ys))
            for n, y0 in enumerate(ys):
                y1 = next((y for y in ys[n + 1:] if y - y0 > 3), None)
                if y1 is None or not zijkant(x0, y0, y1) or not zijkant(x1, y0, y1):
                    continue
                b = [x0 / 2, y0, x1 / 2, y1]
                w, h = b[2] - b[0], y1 - y0
                if min(w, h) < 3.5 or max(w, h) < 9 or max(w, h) > 200:
                    continue
                opr = [e for e in ends if bbafst(b, [e[1], e[2]] * 2) < 1.2 and not (b[0] + 1.2 < e[1] < b[2] - 1.2 and b[1] + 1.2 < e[2] < b[3] - 1.2)]
                if opr and not any(bbafst(b, i["bb"]) == 0 and min(b[2], i["bb"][2]) - max(b[0], i["bb"][0]) > 1 and min(b[3], i["bb"][3]) - max(b[1], i["bb"][1]) > 1
                                   for i in self.symb if i["type"] not in ("instrument", "roerwerk")):
                    kand.append((w * h, b, opr))
        bezet = []
        for opp, b, opr in sorted(kand, key=lambda k: k[0]):
            if any(bbafst(b, o) == 0 and min(b[2], o[2]) - max(b[0], o[0]) > .5 and min(b[3], o[3]) - max(b[1], o[1]) > .5 for o in bezet):
                continue
            bezet.append(b)
            inn = [t["text"] for t in self.ctx["texts"] if bbafst(b, t["bb"]) == 0 and b[0] - 2 < (t["bb"][0] + t["bb"][2]) / 2 < b[2] + 2 and b[1] - 2 < (t["bb"][1] + t["bb"][3]) / 2 < b[3] + 2]
            tag = next((t for t in inn if S.TAG.fullmatch(t)), None)
            if not tag:
                bij = sorted((bbafst(b, t["bb"]), t["text"]) for t in self.ctx["texts"] if S.TAG.fullmatch(t["text"]) and S.voorvoegsel(t["text"]) in ("TA", "PD", "WW", "CF", "EH", "WB"))
                tag = bij[0][1] if bij and bij[0][0] < 12 else None
            if tag and any(i.get("tag") == tag for i in self.symb):
                tag = None
            nm = " ".join(inn)[:80]
            i = f"{self.s}:V{round(b[0], 1)}_{round(b[1], 1)}"
            t = {"TA": "tank", "WW": "wisselaar", "CF": "centrifuge", "EH": "verwarmer", "WB": "vat", "PD": "demper"}.get(S.voorvoegsel(tag or ""), "membraan" if re.search(r"\b(RO|NF|UF)-\d{4}", nm) else "apparaat")
            c_ = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            with self.doe("apparaat", f"Apparaat herkend: {tag or nm or 'zonder naam'}", "middel", f"Hier staat een rechthoek waar {len(opr)} leiding(en) op eindigen.", c_):
                self.p.zet("items", {"id": i, "sheet": self.s, "type": t, "tag": tag, "blok": "", "bb": [round(v, 2) for v in b], "rot": 0, "attrs": {}, "opm": nm, "standen": {}})
                _sluit_aan(self.p, i, 1.2)
                _herken_standen(self.p, i)
            self.symb.append(self.p.items[i])

    def opruimen(self):
        """dubbel getekende stompjes en losse lijntjes"""
        for i, x, y, d, c in self.elk(signaal=True):
            if c["id"] not in self.p.conns or i not in self.p.items:
                continue
            ls = LineString(c["geom"])
            a = c["a"] if c["b"] == i else c["b"]
            for _, o in self.p.bij(self.s, x, y, .3):
                if o["id"] != c["id"] and LineString(o["geom"]).buffer(.3).contains(ls):
                    with self.doe("dubbel", "Dubbel getekend stukje weggehaald", "hoog", "Dit stukje ligt helemaal over een andere leiding.", (x, y)):
                        _los(self.p, c["id"])
                    break
            else:
                if self.p.items[a]["type"] == "eind" and len(self.p.aan[a]) == 1 and len(c["geom"]) == 2 and ls.length < 40:
                    with self.doe("legenda", "Los lijntje weggehaald", "middel", f"Rechte lijn van {ls.length:.0f} mm die aan beide kanten nergens op aansluit.", (x, y)):
                        _los(self.p, c["id"])

    # ---------------- sensoren
    def sensoren(self):
        """waar meet elke sensor? volgorde: dun lijntje, zelfde nummer (stand en toerental), dichtstbij"""
        p = self.p
        lijnen = [g for g in self.ctx["klein"] if len(g) > 1 and math.dist(g[0], g[-1]) > .5]
        punten = [(q, n, e) for n, g in enumerate(lijnen) for e, q in ((0, g[0]), (1, g[-1]))]
        boom = STRtree([box(q[0], q[1], q[0], q[1]) for q, _, _ in punten]) if punten else None
        doel = [i for i in (p.items[j] for j in sorted(p.per_sheet[self.s])) if i["type"] in S.TYPES and i["type"] not in ("afvoer", "sproeier", "monsterpunt", "onbekend")]
        nummer = collections.defaultdict(list)
        for o in doel:
            if m := re.search(r"\d{6}", o.get("tag") or ""):
                nummer[m[0]].append(o)
        tank = ("tank", "vat", "lekbak", "tankwagen")

        def bij_punt(x, y):
            o = min(((bbafst(S.vak(o), [x, y, x, y]), (o["bb"][2] - o["bb"][0]) * (o["bb"][3] - o["bb"][1]), o["id"]) for o in doel), default=(9, 0, None))
            l = [q for q in p.bij(self.s, x, y, .8) if q[1]["medium"] != "signaal" and q[1]["geom"]]
            if l and l[0][0] <= o[0]:
                return {"leiding": l[0][1]["id"], "x": x, "y": y}
            return {"item": o[2]} if o[0] < 1 else None

        def lijntje(bb):
            """dun lijntje vanaf het bolletje volgen, over hooguit vier stukjes"""
            nu, gehad = [], set()
            for k in boom.query(box(bb[0] - .6, bb[1] - .6, bb[2] + .6, bb[3] + .6)) if boom else ():
                q, n, e = punten[k]
                ander = lijnen[n][-1 if e == 0 else 0]
                if bbafst(bb, [*ander, *ander]) > .6:
                    nu.append((ander, n))
            for _ in range(4):
                straks = []
                for q, n in sorted(nu):
                    if n in gehad:
                        continue
                    gehad.add(n)
                    if d := bij_punt(*q):
                        return d
                    for k in boom.query(box(q[0] - .3, q[1] - .3, q[0] + .3, q[1] + .3)):
                        _, m, e = punten[k]
                        if m not in gehad:
                            straks.append((lijnen[m][-1 if e == 0 else 0], m))
                nu = straks
            return None
        for it in sorted((i for i in self.symb if i["type"] == "instrument"), key=lambda i: i["id"]):
            f = S.voorvoegsel(it.get("tag") or "") or next((x for x in it.get("functies") or [] if x), "")
            if f == "MN":
                continue
            bb, (cx, cy) = it["bb"], midden(it)
            stand, naar = f[:1] in ("B", "Z", "G") or f == "SC", None
            m = re.search(r"\d{6}", it.get("tag") or "")
            zelfde = [o for o in nummer.get(m[0], ()) if S.cat(o["type"]) == "klep" or o["type"] in ("pomp", "roerwerk", "centrifuge")] if m and stand else []
            if len(zelfde) == 1:
                naar, zeker, rd = {"item": zelfde[0]["id"]}, "hoog", f"Zelfde nummer als {p.label(zelfde[0]['id'])}."
            elif d := lijntje(bb):
                naar, zeker, rd = d, "hoog", "Er loopt een dun lijntje van de sensor hiernaartoe."
            else:
                kand = []
                for o in doel:
                    a = bbafst(S.vak(o), bb)
                    # LT120207 hoort bij TA120200: de eerste vier cijfers zijn gelijk
                    n = re.search(r"\d{6}", o.get("tag") or "") if o["type"] in tank and f[:1] in ("L", "T", "Q") + (("B",) if f == "BZ" else ()) else None
                    familie = bool(m and n and m[0][:4] == n[0][:4])
                    if a > (35 if familie else 12):
                        continue
                    goed = o["type"] in tank if f[:1] == "L" else S.cat(o["type"]) == "klep" if f == "BS" else o["type"] in ("roerwerk", "pomp", "centrifuge") if f == "SC" else o["type"] == "meethuis" or o["type"] in tank
                    kand.append((a + (0 if goed else 4) + (-12 if familie and f[:1] == "L" else 0) + (10 if m and n and not familie and f[:1] == "L" else 0), a, goed, o["id"], familie))
                for a, c in p.bij(self.s, cx, cy, 12):
                    if c["medium"] != "signaal" and c["geom"] and f[:1] not in ("L", "B", "S"):
                        a = max(0, a - (bb[2] - bb[0]) / 2)
                        kand.append((a + (0 if f.lstrip("mM")[:1] == "F" else 3), a, f.lstrip("mM")[:1] == "F", (c["id"],), False))
                if not kand:
                    continue
                _, a, goed, d, familie = min(kand, key=lambda k: (k[0], str(k[3])))
                naar = {"leiding": d[0], "x": cx, "y": cy} if isinstance(d, tuple) else {"item": d}
                zeker = "hoog" if goed and (a <= 6 or familie and a <= 12) or a <= 2 else "middel" if goed or a <= 6 else "laag"
                rd = f"Staat er {'direct tegenaan' if a < .5 else f'{a:.1f} mm naast'}." + (" Het nummer past bij deze tank." if familie else "")
            if f == "SC" and naar.get("item") and p.items[naar["item"]]["type"] in ("tank", "vat"):
                r = [i["id"] for i in doel if i["type"] == "roerwerk" and i.get("hoort_bij") == naar["item"]]
                if len(r) == 1:
                    naar, rd = {"item": r[0]}, rd + " Toerental hoort bij het roerwerk van deze tank."
            with self.doe("sensor", "", zeker, rd, (cx, cy)) as w:
                w["titel"] = op_koppel_sensor(p, it["id"], naar)[0]

    def alles(self):
        self.onderbrekingen(25, True)
        self.haaks()
        self.onderbrekingen(20, True, ander_medium=True)
        self.t_stukken(1.0, False)
        self.hoeken()
        self.tekenafspraken()
        self.rechthoeken()
        self.t_stukken(1.5, True)
        self.bij_onderdeel()
        self.monstername()
        self.doppen()
        self.t_vooruit()
        self.opruimen()
        self.teksten()
        self.onderbrekingen(45, False)
        self.opruimen()
        self.sensoren()


# ---------------------------------------------------------------- tekeningen koppelen
def _woorden(s):
    return {w for w in re.findall(r"[a-z]+", (s or "").lower()) if len(w) > 2 and w not in ("van", "naar", "line", "p&id")}


def _circuits(t):
    uit = set()
    for m in re.finditer(r"(\d{4})-(\d{2})((?:\s*[/;,]\s*-?\s*\d{2}(?!\d))*)", t or ""):
        for g in (m.group(2) + m.group(3)).split(";"):
            n = [int(x) for x in re.findall(r"\d{2}", g)]
            if re.search(r"/\s*-", g) and len(n) == 2 and n[1] > n[0]:
                n = range(n[0], n[1] + 1)
            uit |= {f"{m.group(1)}-{x:02d}" for x in n}
    return uit


def kopieen(p: Project) -> set[str]:
    """Vlaggen in een oude kopie van hetzelfde schema, onder of boven het echte schema op dezelfde tekening.

    Het echte schema is dat waarvan de codes ook op de andere tekeningen staan."""
    codes, per, uit = collections.defaultdict(set), collections.defaultdict(list), set()
    for i in p.items.values():
        if i["type"] == "verwijzing":
            per[i["sheet"]].append(i)
            if (i.get("ref") or {}).get("code"):
                codes[i["sheet"]].add(i["ref"]["code"].upper())
    y = lambda i: midden(i)[1]
    for l in per.values():
        slot = collections.defaultdict(list)
        for i in l:
            r = i.get("ref") or {}
            if r.get("circuit"):
                slot[r["circuit"], r.get("doel_tag") or r.get("naam")].append(i)
        paren = [sorted(g, key=y) for g in slot.values() if len(g) == 2]
        paren = [g for g in paren if y(g[1]) - y(g[0]) > 100]
        if len(paren) < 4:
            continue
        lo, hi = max(y(g[0]) for g in paren), min(y(g[1]) for g in paren)
        if hi <= lo:
            continue
        # de grens ligt in het grootste gat tussen de twee schema's
        ys = sorted({v for v in map(y, l) if lo <= v <= hi})
        _, grens = max((b - a, (a + b) / 2) for a, b in zip(ys, ys[1:]))
        deel = [[i for i in l if y(i) < grens], [i for i in l if y(i) > grens]]
        n = [sum((i["ref"].get("code") or "?").upper() in codes[i["ref"].get("tekening")] for i in d) for d in deel]
        if n[0] != n[1]:
            uit |= {i["id"] for i in deel[n[0] > n[1]]}
    return uit


def _vlaggen_bij(p: Project, start: str, kleppen: int = 3) -> list[str]:
    """vlaggen die vanaf dit onderdeel over dezelfde tekening te bereiken zijn, dichtstbijzijnde eerst"""
    gezien, q, uit = {start: 0}, [(0, start)], []
    while q:
        d, x = heapq.heappop(q)
        if d > gezien[x]:
            continue
        t = p.items[x]["type"]
        if t == "verwijzing" and x != start:
            uit.append(x)
            continue
        if x != start and S.cat(t) == "apparaat":
            continue
        for ci in sorted(p.aan[x]):
            c = p.conns[ci]
            if not c["geom"] or c["medium"] == "signaal":
                continue
            y = c["b"] if c["a"] == x else c["a"]
            w = d + (p.items[y]["type"] not in ("knoop", "verwijzing"))
            if w <= kleppen and w < gezien.get(y, 99):
                gezien[y] = w
                heapq.heappush(q, (w, y))
    return uit


def koppel_tekeningen(p: Project):
    """verwijzingen tussen tekeningen aan elkaar koppelen; opnieuw te draaien, bestaande koppelingen blijven"""
    V, kopie = [], kopieen(p)
    for it in p.items.values():
        if it["type"] == "verwijzing" and it["id"] not in kopie:
            r = it.get("ref") or {}
            pijl = None
            for c in p.aan[it["id"]]:
                d = p.conns[c]
                if d["geom"] and abs(d["dir"]) == 1:
                    pijl = "in" if (d["a"] == it["id"]) == (d["dir"] == 1) else "uit"
            V.append({"id": it["id"], "s": it["sheet"], "code": (r.get("code") or "").upper() or None, "dwg": r.get("tekening"), "naam": r.get("naam") or "", "vlag": r.get("richting"),
                      "pijl": pijl, "cip": r.get("circuit"), "doel": r.get("doel_tag"), "med": {p.conns[c]["medium"] for c in p.aan[it["id"]] if p.conns[c]["geom"]}})
    V.sort(key=lambda v: v["id"])
    af = {i["id"] for i in p.items.values() if i["type"] == "verwijzing" and any(not p.conns[c]["geom"] for c in p.aan[i["id"]])}
    # door de gebruiker losgemaakte koppelingen niet opnieuw leggen
    verboden = {frozenset(c["params"].get("paar", [])) for c in p.changes if c["op"] == "tekening" and c["status"] == "terug"}
    heeft = p.sheets
    n = 0

    def koppel(c, o, zeker, hoe, beide=True):
        nonlocal n
        if frozenset((c["id"], o["id"])) in verboden:
            return
        af.add(c["id"])
        if beide:
            af.add(o["id"])
        stem = sum((1 if (x["pijl"] or x["vlag"]) == "uit" else -1) * sg * (3 if x["pijl"] else 1) for x, sg in ((c, 1), (o, -1)) if x["pijl"] or x["vlag"])
        a, b = (c, o) if stem >= 0 else (o, c)
        it = p.items[a["id"]]
        m = {p.conns[q]["medium"] for x in (a, b) for q in p.aan[x["id"]] if p.conns[q]["geom"]}
        with p.wijziging("auto", "tekening", titel=f"Tekening {a['s']} gekoppeld aan {b['s']}" + (f" ({a['code'] or b['code']})" if a["code"] or b["code"] else ""), reden=hoe, zeker=zeker,
                         sheet=a["s"], plek=list(midden(it)), params={"paar": [a["id"], b["id"]]}):
            for v in (a, b):
                if f"{v['id']}|aansl" not in p.ports:
                    x, y = midden(p.items[v["id"]])
                    p.zet("ports", {"item": v["id"], "naam": "aansl", "x": round(x, 2), "y": round(y, 2), "medium": None, "vrij": 0})
            i = _leiding(p, a["id"], "aansl", b["id"], "aansl", sorted(m)[0] if m else "product", [], "auto")
            if stem:
                p.pas("conns", i, dir=1, dirbron="verwijzing")
        n += 1
    vrij = lambda v: v["id"] not in af
    # hoofdleiding tussen een CIP-set en zijn verdeelschema: 'CIP+ 9011' hoort bij 'CIP+ 9011', en niet bij de retour
    hoofd = lambda v: (m := re.match(r"CIP ?([+-]) ?(\d{4})(?![\d-])", v["naam"])) and m.groups()
    for c in V:
        if vrij(c) and c["dwg"] in heeft and c["dwg"] != c["s"] and (h := hoofd(c)) and h[1] == c["s"]:
            k = [o for o in V if vrij(o) and o["s"] == c["dwg"] and hoofd(o) == h]
            if len(k) == 1:
                koppel(c, k[0], "hoog" if k[0]["code"] == c["code"] else "middel", f"Beide vlaggen heten CIP{h[0]} {h[1]}.")
    for c in V:
        if vrij(c) and c["code"] and c["dwg"] in heeft and c["dwg"] != c["s"]:
            k = [o for o in V if vrij(o) and o["s"] == c["dwg"] and o["code"] == c["code"] and o["id"] != c["id"] and o["dwg"] in (c["s"], None, o["s"])]
            if k:
                koppel(c, k[0], "hoog", f"Beide vlaggen hebben code {c['code']} en verwijzen naar elkaars tekening.")
    for c in V:
        if vrij(c) and c["code"]:
            k = [o for o in V if vrij(o) and o["id"] != c["id"] and o["code"] == c["code"] and o["s"] != c["s"] and (c["dwg"] == o["s"] or o["dwg"] == c["s"])]
            if len(k) == 1:
                koppel(c, k[0], "middel", f"Zelfde code {c['code']}; maar één van de twee noemt de andere tekening.")
    titel = {s: set(re.findall(r"[a-z]{4,}|\d+", v["titel"].lower().replace("t/m", "tm"))) for s, v in heeft.items()}
    tw = lambda t: set(re.findall(r"[a-z]{4,}|\d+", t.lower().replace("t/m", "tm")))
    for c in V:
        if vrij(c) and c["code"]:
            k = [o for o in V if vrij(o) and o["id"] != c["id"] and o["code"] == c["code"] and o["s"] != c["s"] and (o["dwg"] in (None, c["s"]) or o["dwg"] not in heeft)
                 and titel[o["s"]] and titel[o["s"]] <= tw(c["naam"]) and titel[c["s"]] & tw(o["naam"])]
            if len(k) == 1:
                koppel(c, k[0], "middel", "Zelfde code en de naam op de vlag past; het tekeningnummer op de vlag klopt niet.")
    for c in V:
        if vrij(c) and c["dwg"] in heeft and c["dwg"] != c["s"]:
            k = []
            for o in V:
                if vrij(o) and o["s"] == c["dwg"] and (not o["dwg"] or o["dwg"] == c["s"]) and not (c["vlag"] and c["vlag"] == o["vlag"]):
                    a, b = _woorden(c["naam"]), _woorden(o["naam"])
                    j = len(a & b) / max(1, len(a | b))
                    if j >= .25:
                        k.append((-j, o["id"], o))
            if k:
                j, _, o = min(k)
                koppel(c, o, "middel" if j <= -.6 else "laag", f"De omschrijvingen lijken op elkaar: '{c['naam'][:40]}' en '{o['naam'][:40]}'.")
    for c in V:
        if vrij(c) and not c["code"] and c["dwg"] and c["dwg"] != c["s"]:
            k1 = [x for x in V if vrij(x) and not x["code"] and x["s"] == c["s"] and x["dwg"] == c["dwg"]]
            k2 = [x for x in V if vrij(x) and not x["code"] and x["s"] == c["dwg"] and x["dwg"] == c["s"]]
            if len(k1) == len(k2) == 1:
                koppel(c, k2[0], "middel", "Dit zijn de enige twee vlaggen tussen deze tekeningen.")
    cip = [v for v in V if v["cip"] and v["s"].startswith("4")]
    for c in V:
        if vrij(c) and not c["s"].startswith("4") and (c["dwg"] or "").startswith("4") and (w := _circuits(c["naam"])):
            for a in cip:
                if vrij(a) and a["s"] == c["dwg"] and _circuits(a["cip"]) & w:
                    koppel(a, c, "middel", f"Zelfde CIP-circuit {', '.join(sorted(_circuits(a['cip']) & w))}.", beide=False)
    # één vlag kan bij meer vlaggen horen: een CIP-leiding die op de andere tekening naar meerdere tanks gaat
    for c in V:
        if vrij(c) and c["code"] and c["dwg"] in heeft and c["dwg"] != c["s"]:
            k = [o for o in V if o["s"] == c["dwg"] and o["code"] == c["code"] and (o["dwg"] == c["s"] or not o["dwg"] and "cip" in o["med"])]
            if len(k) == 1 and ("cip" in c["med"]) == ("cip" in k[0]["med"]):
                koppel(c, k[0], "hoog" if k[0]["dwg"] else "middel", f"Zelfde code {c['code']}. Deze leiding gaat naar meer plekken en deelt daarom één vlag op tekening {c['dwg']}.")
    # de vlag noemt de klep waar hij uitkomt
    per_tag = collections.defaultdict(list)
    for i in p.items.values():
        if i.get("tag") and i["type"] in S.TYPES:
            per_tag[i["tag"]].append(i)
    vlag = {v["id"]: v for v in V}
    for c in V:
        if vrij(c) and c["doel"] and len(d := [i for i in per_tag[c["doel"]] if i["sheet"] != c["s"]]) == 1:
            wc = _circuits(c["cip"])
            for o in (vlag[x] for x in _vlaggen_bij(p, d[0]["id"]) if x in vlag):
                if o["dwg"] == c["s"] and (wc & _circuits(o["naam"]) if wc else vrij(o) and "cip" not in o["med"]):
                    koppel(c, o, "middel", f"De vlag noemt {c['doel']}; die zit op tekening {o['s']} aan deze vlag" + (" en het CIP-circuit is hetzelfde." if wc else "."))
                    # aanvoer en retour staan samen getekend: de andere van het paar hoort dan bij de andere vlag
                    if not wc:
                        naam = lambda v: v["naam"].split(" / ")[0].lower()
                        naast = {p.conns[q][e] for q in p.aan[c["id"]] for e in "ab"}
                        naast |= {p.conns[q][e] for x in list(naast) if p.items[x]["type"] == "knoop" for q in p.aan[x] for e in "ab"}
                        k1 = [v for v in V if vrij(v) and v["id"] in naast and naam(v) == naam(c)]
                        k2 = [v for v in V if vrij(v) and v["s"] == o["s"] and v["dwg"] == c["s"] and v["naam"] == o["naam"] and v["med"] == o["med"]]
                        if len(k1) == len(k2) == 1:
                            koppel(k1[0], k2[0], "middel", f"Hoort als paar bij {c['code'] or 'de vlag ernaast'}: aanvoer en retour.")
                    break
    # een code die maar twee keer voorkomt, bij hetzelfde medium
    for c in V:
        if vrij(c) and c["code"] and len(c["code"]) > 2:
            k = [o for o in V if o["code"] == c["code"] and o["id"] != c["id"]]
            if len(k) == 1 and vrij(k[0]) and k[0]["s"] != c["s"] and c["med"] and c["med"] == k[0]["med"] and "cip" not in c["med"]:
                koppel(c, k[0], "middel", f"Code {c['code']} staat maar op twee vlaggen, met hetzelfde medium. Het tekeningnummer op de vlag klopt niet.")
    return n


# ---------------------------------------------------------------- medium op de servicelaag
def mediumzaden(p: Project, sheet: str, texts: list) -> tuple[list, list]:
    """teksten die zeggen wat er in een leiding ([x, y, medium]) of tank ([id, medium]) zit"""
    lijn, tank = [], []
    vaten = [i for i in p.items.values() if i["type"] in ("tank", "vat")]
    for t in texts:
        k = S.stof(t["text"])[0] if len(t["text"]) < 45 and t["laag"] not in ("Verwijzing", "Annotation") else None
        if not k:
            continue
        x0, y0, x1, y1 = t["bb"]
        v = [i for i in vaten if i["bb"][0] <= x0 and i["bb"][1] <= y0 and i["bb"][2] >= x1 and i["bb"][3] >= y1]
        if v:
            tank.append([v[0]["id"], k])
            continue
        vak, best = box(x0, y0, x1, y1), None
        for _, c in p.bij(sheet, (x0 + x1) / 2, (y0 + y1) / 2, math.hypot(x1 - x0, y1 - y0) / 2 + 5):
            if c["medium"] != "signaal" and c["geom"]:
                l = LineString(c["geom"])
                if (d := l.distance(vak)) < 5 and (best is None or d < best[0]):
                    q = l.interpolate(l.project(vak.centroid))
                    best = (d, c, q)
        if best and best[1].get("mlaag"):
            lijn.append([round(best[2].x, 2), round(best[2].y, 2), k])
    return lijn, tank


def media(p: Project) -> int:
    """Op de servicelaag staan allerlei hulpstromen door elkaar. Wat erin zit volgt uit vlaggen, teksten, tanks, aansluitende
    leidingen en wat met de hand gezet is; het dichtstbijzijnde bewijs telt. Zonder bewijs blijft het onbekend."""
    dienst = set(S.MEDIA) - {"product", "cip", "signaal", "overig", "service"}
    af, vrij = [], {i for i, c in p.conns.items() if c.get("mlaag")}
    for ci in vrij:
        c = p.conns[ci]
        for e in "ab":
            it = p.items[c[e]]
            if it["type"] == "verwijzing" and (k := S.stof((it.get("ref") or {}).get("naam")))[0]:
                af.append((k[1], ci, k[0]))
            elif it["type"] == "ontluchting":
                af.append((3, ci, "ontluchting"))
    for s, kop in p.sheets.items():
        for x, y, k in kop.get("zaden") or ():
            if l := [c["id"] for _, c in p.bij(s, x, y, .5) if c["id"] in vrij]:
                af.append((1 if k != "water" else 8, l[0], k))
        for i, k in kop.get("zaden_tank") or ():
            af += [(3 if k != "water" else 8, c, k) for c in p.aan.get(i, ()) if c in vrij]
        if (k := S.stof(kop["titel"])[0]) and k not in ("dosering", "chemie", "afvalwater"):
            af += [(30, ci, k) for i in p.per_sheet[s] for ci in p.aan[i] if ci in vrij and p.conns[ci]["sheet"] == s]
    # waar leidingen in elkaar overlopen: (kosten, leidingen)
    buur = collections.defaultdict(list)
    for i, it in p.items.items():
        if not (l := p.aan[i]) or it["type"] in ("tank", "vat"):
            continue
        if it["type"] in ("knoop", "verwijzing"):
            groepen = [(1, list(l))]
        else:
            per = collections.defaultdict(list)
            for c in l:
                for e in "ab":
                    if p.conns[c][e] == i:
                        per[p.conns[c][e + "p"]].append(c)
            groepen = [(6, [c for q in g for c in per.get(q, ())]) for st, gg in (it.get("standen") or {}).items()
                       if not st.startswith("lichten") and not (it["type"] == "mixproof" and st.startswith("open")) for g in gg]
        for kost, g in groepen:
            for c in g:
                if p.conns[c]["medium"] != "signaal":
                    buur[c] += [(kost, d) for d in g if d != c and d in vrij]
    for ci, c in p.conns.items():
        if ci not in vrij and (c["medium"] in dienst or c.get("mbron") == "hand"):
            af += [(kost, d, c["medium"]) for kost, d in buur[ci]]
    heapq.heapify(af)
    uit = {}
    while af:
        d, ci, k = heapq.heappop(af)
        if ci in uit:
            continue
        uit[ci] = k
        for kost, b in buur[ci]:
            if b not in uit:
                heapq.heappush(af, (d + kost, b, k))
    n = 0
    for ci in vrij:
        c = p.conns[ci]
        if c["medium"] != (m := uit.get(ci, "service")):
            c["medium"] = m
            n += 1
            if p.db:
                p.db.execute("UPDATE conns SET medium=?, json=? WHERE id=?", (m, p._rij("conns", ci, c)[-1], ci))
    if p.db:
        p.db.commit()
    return n


def afleiden(p: Project) -> int:
    """alles wat uit de tekening volgt opnieuw uitrekenen: medium en stroomrichting"""
    return media(p) + richtingen(p)


# ---------------------------------------------------------------- stroomrichting
def richtingen(p: Project) -> int:
    """richting afleiden uit pijlen, verwijzingen en afvoeren; handmatig gezette richtingen blijven staan. Geen reparatie, dus geen logregel."""
    D, vast = {}, {}
    for c in p.conns.values():
        if c["medium"] == "signaal":
            continue
        if c["dirbron"] in ("pijl", "hand", "verwijzing"):
            D[c["id"]] = c["dir"] if abs(c["dir"]) == 1 else 0
            vast[c["id"]] = c["dirbron"]
    kant = collections.defaultdict(list)
    for c in p.conns.values():
        if c["medium"] != "signaal":
            for e in "ab":
                kant[(c[e], c[e + "p"] if p.items[c[e]]["type"] in S.TYPES else "")].append((c["id"], e))
    inn = lambda ci, e: D.get(ci, 0) * (1 if e == "b" else -1)  # +1 = stroomt dit punt in

    def zet(ci, e, r, bron):
        if ci in D or ci in vast:
            return False
        D[ci] = r * (1 if e == "b" else -1)
        vast[ci] = bron
        return True
    q = []
    for (i, po), l in kant.items():
        it = p.items[i]
        r = None
        if it["type"] == "verwijzing":
            r = {"in": -1, "uit": 1}.get((it.get("ref") or {}).get("richting"))
        elif it["type"] == "afvoer" or it["type"] == "lekpunt":
            r = 1
        elif po.startswith("LEK"):
            r = -1
        elif it["type"] == "grens" and "lucht" in (it.get("opm") or "").lower():
            r = -1
        if r:
            for ci, e in l:
                if p.conns[ci]["geom"]:
                    zet(ci, e, r, "afgeleid")
    door = {}
    for i, it in p.items.items():
        gs = {tuple(sorted(g)) for st, gg in (it.get("standen") or {}).items() if "lichten" not in st for g in gg if len(g) == 2}
        for g in gs:
            door.setdefault((i, g[0]), (i, g[1]))
            door.setdefault((i, g[1]), (i, g[0]))

    def verspreid():
        q = list(kant)
        while q:
            k = q.pop()
            i, po = k
            l = kant[k]
            nu = []
            if p.items[i]["type"] == "knoop":
                f = [inn(*x) for x in l]
                on = [x for x, v in zip(l, f) if v == 0 and x[0] not in vast]
                kn = [v for v in f if v]
                if len(on) == 1 and len(kn) == len(l) - 1 and kn and (all(v > 0 for v in kn) or all(v < 0 for v in kn)):
                    if zet(*on[0], -kn[0], "afgeleid"):
                        nu.append(on[0][0])
            elif k in door and len(l) == 1 and len(kant.get(door[k], ())) == 1:
                a, b = l[0], kant[door[k]][0]
                if inn(*a) and not inn(*b):
                    if zet(*b, -inn(*a), "afgeleid"):
                        nu.append(b[0])
            elif p.items[i]["type"] == "verwijzing" and len(l) > 1:
                pass
            for ci in nu:
                c = p.conns[ci]
                for e in "ab":
                    kk = (c[e], c[e + "p"] if p.items[c[e]]["type"] in S.TYPES else "")
                    q.append(kk)
    verspreid()
    for (i, po), l in list(kant.items()):
        if p.items[i]["type"] in ("tank", "vat") and (po[:1] in ("B", "O") or po.startswith("CIP")):
            for ci, e in l:
                zet(ci, e, -1 if po[0] == "O" else 1, "aanname")
    verspreid()
    n = 0
    for ci, c in p.conns.items():
        if c["medium"] == "signaal" or c["dirbron"] in ("pijl", "hand", "verwijzing"):
            continue
        d, b = D.get(ci, 0), vast.get(ci, "") if D.get(ci) else ""
        if (c["dir"], c["dirbron"]) != (d, b):
            c["dir"], c["dirbron"] = d, b
            n += 1
            if p.db:
                p.db.execute("UPDATE conns SET dir=?, json=? WHERE id=?", (d, p._rij("conns", ci, c)[-1], ci))
    if p.db:
        p.db.commit()
    return n


def herstel_tekening(p: Project, sheet: str, ctx: dict):
    Herstel(p, sheet, ctx).alles()
