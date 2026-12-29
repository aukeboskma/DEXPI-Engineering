"""Het project: alles in het geheugen, elke wijziging meteen in één SQLite-bestand.

Elke wijziging (automatisch herstel, gebruiker of AI) loopt via `Project.wijziging(...)`.
Die bewaart de oude en nieuwe rijen, zodat alles zichtbaar én terug te draaien is.
"""
from __future__ import annotations

import collections
import contextlib
import copy
import datetime as dt
import json
import math
import sqlite3
import threading
import zlib
from pathlib import Path

from . import soorten as S

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(sleutel TEXT PRIMARY KEY, waarde TEXT);
CREATE TABLE IF NOT EXISTS sheets(id TEXT PRIMARY KEY, titel TEXT, rev INTEGER, bestand TEXT, json TEXT, tekens BLOB);
CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, sheet TEXT, type TEXT, tag TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS ports(id TEXT PRIMARY KEY, item TEXT, naam TEXT, x REAL, y REAL, medium TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS conns(id TEXT PRIMARY KEY, sheet TEXT, a TEXT, ap TEXT, b TEXT, bp TEXT, medium TEXT, dir INTEGER, json TEXT);
CREATE TABLE IF NOT EXISTS changes(id INTEGER PRIMARY KEY, tijd TEXT, wie TEXT, op TEXT, sheet TEXT, titel TEXT, reden TEXT, zeker TEXT, status TEXT, params TEXT, plek TEXT, rijen TEXT);
CREATE INDEX IF NOT EXISTS i_items_sheet ON items(sheet);
CREATE INDEX IF NOT EXISTS i_items_tag ON items(tag);
CREATE INDEX IF NOT EXISTS i_conns_sheet ON conns(sheet);
CREATE INDEX IF NOT EXISTS i_changes_sheet ON changes(sheet);
"""
TABELLEN = ("items", "ports", "conns")
CEL = 20.0
GEBRUIKER = "jij"


class Fout(ValueError):
    """Iets wat niet kan; de tekst gaat letterlijk naar de gebruiker of de AI."""


def pid(item: str, naam: str) -> str:
    return f"{item}|{naam}"


def _kaal(t, r):
    """rij zonder afgeleide stroomrichting en afgeleid medium: die worden steeds opnieuw berekend en tellen niet als wijziging"""
    if t == "conns" and r and r.get("mlaag"):
        r = {**r, "medium": r["mlaag"]}
    if t == "conns" and r and r.get("dirbron") in ("", "afgeleid", "aanname"):
        return {**r, "dir": 0, "dirbron": ""}
    return r


def lijnpunt(geom, x, y):
    """dichtstbijzijnde punt op een lijn: (afstand, segment, px, py)"""
    best = (1e9, 0, x, y)
    for n, ((ax, ay), (bx, by)) in enumerate(zip(geom, geom[1:])):
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2)) if l2 else 0.0
        px, py = ax + t * dx, ay + t * dy
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            best = (d, n, px, py)
    return best


class Project:
    def __init__(self, pad: str | Path | None = None):
        self.pad = Path(pad) if pad else None
        self.slot = threading.RLock()
        self.sheets: dict[str, dict] = {}
        self.items: dict[str, dict] = {}
        self.ports: dict[str, dict] = {}
        self.conns: dict[str, dict] = {}
        self.meta: dict[str, str] = {}
        self.changes: list[dict] = []
        self.op_change: dict[int, dict] = {}
        self.aan = collections.defaultdict(set)  # item -> leidingen
        self.poorten = collections.defaultdict(set)  # item -> poort-id's
        self.per_sheet = collections.defaultdict(set)  # sheet -> item-id's
        self._rooster: dict[tuple, set] = collections.defaultdict(set)
        self._tx: dict | None = None
        self.acties: list[tuple[str, int]] = []  # stappen van de gebruiker, voor ongedaan maken
        self.herdoe: list[tuple[str, int]] = []
        self.versie = 0
        self.db = None
        if self.pad:
            self.pad.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.pad, check_same_thread=False, timeout=1)
            try:
                # één programma tegelijk per project: twee kopieën in het geheugen zouden elkaars werk overschrijven
                self.db.execute("PRAGMA locking_mode=EXCLUSIVE")
                self.db.execute("PRAGMA journal_mode=WAL")
                self.db.execute("PRAGMA synchronous=NORMAL")
                self.db.executescript(SCHEMA)
                self.db.execute("BEGIN IMMEDIATE")
                self.db.commit()
            except sqlite3.OperationalError as e:
                self.db.close()
                raise Fout(f"Het project '{self.pad.stem}' is al open in een ander venster of door de AI-koppeling.") from e
            except sqlite3.DatabaseError as e:
                self.db.close()
                raise Fout(f"'{self.pad.name}' is geen geldig projectbestand.") from e
            self._laad()

    # ------------------------------------------------------------ laden en bewaren
    def _laad(self):
        q = self.db.execute
        self.meta = dict(q("SELECT sleutel, waarde FROM meta"))
        for (j,) in q("SELECT json FROM sheets"):
            s = json.loads(j)
            self.sheets[s["id"]] = s
        for t in TABELLEN:
            for i, j in q(f"SELECT id, json FROM {t}"):
                self._zet(t, i, json.loads(j))
        for r in q("SELECT id,tijd,wie,op,sheet,titel,reden,zeker,status,params,plek FROM changes ORDER BY id"):
            c = dict(zip(("id", "tijd", "wie", "op", "sheet", "titel", "reden", "zeker", "status"), r[:9]), params=json.loads(r[9]), plek=json.loads(r[10]))
            self.changes.append(c)
            self.op_change[c["id"]] = c
        self.acties = [("w", c["id"]) for c in self.changes if c["wie"] == GEBRUIKER and c["status"] == "ok"]

    def vergeet(self, weg: set[int]):
        """regels uit het logboek halen (alleen bij opnieuw inladen)"""
        with self.slot:
            self.changes = [c for c in self.changes if c["id"] not in weg]
            self.op_change = {c["id"]: c for c in self.changes}
            self.acties = [a for a in self.acties if a[1] not in weg]
            self.herdoe.clear()
            if self.db:
                with self.db:
                    self.db.executemany("DELETE FROM changes WHERE id=?", [(i,) for i in weg])

    def zet_meta(self, k: str, v: str):
        with self.slot:
            self.meta[k] = v
            if self.db:
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))

    @property
    def eigen_blokken(self) -> dict[str, str]:
        return json.loads(self.meta.get("blokken", "{}"))

    def tekens(self, sheet: str) -> bytes:
        r = self.db.execute("SELECT tekens FROM sheets WHERE id=?", (sheet,)).fetchone()
        return zlib.decompress(r[0]) if r else b"{}"

    def _rij(self, t, i, r):
        j = json.dumps(r, ensure_ascii=False, separators=(",", ":"))
        if t == "items":
            return (i, r["sheet"], r["type"], r.get("tag"), j)
        if t == "ports":
            return (i, r["item"], r["naam"], r["x"], r["y"], r.get("medium"), j)
        return (i, r["sheet"], r["a"], r["ap"], r["b"], r["bp"], r["medium"], r["dir"], j)

    def _schrijf(self, t, i, r):
        if r is None:
            self.db.execute(f"DELETE FROM {t} WHERE id=?", (i,))
        else:
            v = self._rij(t, i, r)
            self.db.execute(f"INSERT OR REPLACE INTO {t} VALUES({','.join('?' * len(v))})", v)

    # ------------------------------------------------------------ rijen in het geheugen
    def _cellen(self, c):
        for (ax, ay), (bx, by) in zip(c["geom"], c["geom"][1:]):
            for i in range(math.floor(min(ax, bx) / CEL), math.floor(max(ax, bx) / CEL) + 1):
                for j in range(math.floor(min(ay, by) / CEL), math.floor(max(ay, by) / CEL) + 1):
                    yield (c["sheet"], i, j)

    def _zet(self, t, i, r):
        d = getattr(self, t)
        oud = d.get(i)
        if oud is not None:
            if t == "conns":
                self.aan[oud["a"]].discard(i)
                self.aan[oud["b"]].discard(i)
                for k in self._cellen(oud):
                    self._rooster[k].discard(i)
            elif t == "ports":
                self.poorten[oud["item"]].discard(i)
            else:
                self.per_sheet[oud["sheet"]].discard(i)
        if r is None:
            d.pop(i, None)
            return
        d[i] = r
        if t == "conns":
            self.aan[r["a"]].add(i)
            self.aan[r["b"]].add(i)
            for k in self._cellen(r):
                self._rooster[k].add(i)
        elif t == "ports":
            self.poorten[r["item"]].add(i)
        else:
            self.per_sheet[r["sheet"]].add(i)

    def zet(self, t: str, r: dict):
        """rij toevoegen of vervangen, binnen een wijziging"""
        i = pid(r["item"], r["naam"]) if t == "ports" else r["id"]
        if self._tx is not None and (t, i) not in self._tx:
            self._tx[(t, i)] = copy.deepcopy(getattr(self, t).get(i))
        self._zet(t, i, r)

    def pas(self, t: str, i: str, **velden):
        r = copy.deepcopy(getattr(self, t)[i])
        r.update(velden)
        self.zet(t, r)
        return r

    def weg(self, t: str, i: str):
        if self._tx is not None and (t, i) not in self._tx:
            self._tx[(t, i)] = copy.deepcopy(getattr(self, t).get(i))
        self._zet(t, i, None)

    # ------------------------------------------------------------ wijzigingen
    @contextlib.contextmanager
    def wijziging(self, wie: str, op: str, titel: str = "", reden: str = "", zeker: str = "hoog", params: dict | None = None, sheet: str = "", plek=None):
        with self.slot:
            if self._tx is not None:
                raise RuntimeError("geneste wijziging")
            self._tx = {}
            c = {"id": (self.changes[-1]["id"] + 1) if self.changes else 1, "tijd": dt.datetime.now().isoformat(timespec="seconds"), "wie": wie, "op": op,
                 "sheet": sheet, "titel": titel, "reden": reden, "zeker": zeker, "status": "nieuw" if wie == "auto" or wie.startswith("AI") else "ok",
                 "params": params or {}, "plek": plek}
            try:
                yield c
            except BaseException:
                for (t, i), oud in self._tx.items():
                    self._zet(t, i, oud)
                self._tx = None
                raise
            rijen = [[t, i, oud, copy.deepcopy(getattr(self, t).get(i))] for (t, i), oud in self._tx.items()]
            rijen = [r for r in rijen if r[2] != r[3]]
            self._tx = None
            if not rijen:
                c["id"] = 0
                return
            c["n"] = len(rijen)
            self._leg_vast(c, rijen)

    def _leg_vast(self, c, rijen):
        self.changes.append(c)
        self.op_change[c["id"]] = c
        self.versie += 1
        if self.db:
            with self.db:
                for t, i, _, na in rijen:
                    self._schrijf(t, i, na)
                self.db.execute("INSERT INTO changes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                (c["id"], c["tijd"], c["wie"], c["op"], c["sheet"], c["titel"], c["reden"], c["zeker"], c["status"],
                                 json.dumps(c["params"], ensure_ascii=False), json.dumps(c["plek"]), json.dumps(rijen, ensure_ascii=False, separators=(",", ":"))))
        else:
            c["rijen"] = rijen

    def rijen(self, c: dict) -> list:
        if "rijen" in c:
            return c["rijen"]
        return json.loads(self.db.execute("SELECT rijen FROM changes WHERE id=?", (c["id"],)).fetchone()[0])

    def status(self, c: dict, status: str):
        with self.slot:
            c["status"] = status
            self.versie += 1
            if self.db:
                with self.db:
                    self.db.execute("UPDATE changes SET status=? WHERE id=?", (status, c["id"]))

    def _pas_toe(self, rijen):
        for t, i, r in rijen:
            self._zet(t, i, copy.deepcopy(r))
        if self.db:
            with self.db:
                for t, i, r in rijen:
                    self._schrijf(t, i, r)

    def terug(self, c: dict):
        """Eén wijziging ongedaan maken. Later werk op dezelfde plek blijft beschermd."""
        with self.slot:
            if c["status"] == "terug":
                raise Fout("Deze wijziging is al teruggedraaid.")
            rijen = self.rijen(c)
            anders = [(t, i) for t, i, _, na in rijen if _kaal(t, getattr(self, t).get(i)) != _kaal(t, na)]
            if anders:
                later = [d for d in self.changes if d["id"] > c["id"] and d["status"] != "terug" and {(r[0], r[1]) for r in self.rijen(d)} & set(anders)]
                n = later[0] if later else None
                raise Fout("Hier is later nog iets aan veranderd" + (f": #{n['id']} {n['titel']} ({n['wie']}). Draai die eerst terug." if n else "."))
            self._pas_toe([(t, i, oud) for t, i, oud, _ in rijen])
            self.status(c, "terug")

    def opnieuw(self, c: dict):
        with self.slot:
            rijen = self.rijen(c)
            if any(_kaal(t, getattr(self, t).get(i)) != _kaal(t, oud) for t, i, oud, _ in rijen):
                raise Fout("Opnieuw uitvoeren kan niet meer: er is intussen iets veranderd.")
            self._pas_toe([(t, i, na) for t, i, _, na in rijen])
            self.status(c, "ok")

    # ------------------------------------------------------------ hele tekening vervangen
    def laad_sheet(self, kop: dict, items: list, ports: list, conns: list, changes: list, tekens: bytes):
        """Resultaat van een import overnemen; vervangt de vorige versie van deze tekening."""
        with self.slot:
            s = kop["id"]
            oud = list(self.per_sheet[s])
            weg_c = {c for i in oud for c in self.aan[i]} | {i for i, c in self.conns.items() if c["sheet"] == s}
            weg_p = {q for i in oud for q in self.poorten[i]}
            for i in weg_c:
                self._zet("conns", i, None)
            for i in weg_p:
                self._zet("ports", i, None)
            for i in oud:
                self._zet("items", i, None)
            for t, rr in (("items", items), ("ports", ports), ("conns", conns)):
                for r in rr:
                    self._zet(t, pid(r["item"], r["naam"]) if t == "ports" else r["id"], r)
            self.sheets[s] = kop
            self.changes = [c for c in self.changes if not (c["sheet"] == s and c["wie"] == "auto")]
            n = self.changes[-1]["id"] if self.changes else 0
            nieuw = []
            for c in changes:
                n += 1
                rr = c.pop("rijen")
                c["id"] = n
                nieuw.append((c, rr))
                self.changes.append(c)
            self.op_change = {c["id"]: c for c in self.changes}
            self.acties = [a for a in self.acties if a[1] in self.op_change]
            self.herdoe.clear()
            self.versie += 1
            if self.db:
                with self.db:
                    self.db.executemany("DELETE FROM conns WHERE id=?", [(i,) for i in weg_c])
                    self.db.executemany("DELETE FROM ports WHERE id=?", [(i,) for i in weg_p])
                    self.db.executemany("DELETE FROM items WHERE id=?", [(i,) for i in oud])
                    self.db.execute("DELETE FROM changes WHERE sheet=? AND wie='auto'", (s,))
                    self.db.execute("INSERT OR REPLACE INTO sheets VALUES(?,?,?,?,?,?)", (s, kop["titel"], kop["rev"], kop["bestand"], json.dumps(kop, ensure_ascii=False), zlib.compress(tekens, 6)))
                    for t, rr in (("items", items), ("ports", ports), ("conns", conns)):
                        for r in rr:
                            self._schrijf(t, pid(r["item"], r["naam"]) if t == "ports" else r["id"], r)
                    self.db.executemany("INSERT INTO changes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [
                        (c["id"], c["tijd"], c["wie"], c["op"], c["sheet"], c["titel"], c["reden"], c["zeker"], c["status"], json.dumps(c["params"], ensure_ascii=False),
                         json.dumps(c["plek"]), json.dumps(rr, ensure_ascii=False, separators=(",", ":"))) for c, rr in nieuw])

    def wis_sheet(self, s: str):
        with self.slot:
            self.laad_sheet({"id": s, "titel": "", "rev": 0, "bestand": ""}, [], [], [], [], b"{}")
            self.sheets.pop(s, None)
            if self.db:
                with self.db:
                    self.db.execute("DELETE FROM sheets WHERE id=?", (s,))

    def kopie(self, doel: str | Path):
        with self.slot, sqlite3.connect(doel) as d:
            self.db.backup(d)
        d.close()

    def sluit(self):
        if self.db:
            with self.slot:
                self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self.db.close()
                self.db = None

    # ------------------------------------------------------------ zoeken
    def item(self, ref: str) -> dict:
        """Onderdeel op id, tag of 'tekening/tag'."""
        ref = (ref or "").strip()
        if ref in self.items:
            return self.items[ref]
        sheet, tag = ref.split("/", 1) if "/" in ref else ("", ref)
        hit = [i for i in self.items.values() if (i.get("tag") or "").lower() == tag.lower() and (not sheet or i["sheet"] == sheet)]
        if not hit:
            raise Fout(f"'{ref}' niet gevonden.")
        if len(hit) > 1:
            raise Fout(f"'{ref}' komt {len(hit)} keer voor. Kies één id: " + ", ".join(i["id"] for i in hit[:8]))
        return hit[0]

    def label(self, i: str) -> str:
        it = self.items.get(i)
        if not it:
            return i
        if it.get("tag"):
            return it["tag"]
        if it["type"] == "verwijzing":
            r = it.get("ref") or {}
            return "→ " + " ".join(str(x) for x in (r.get("tekening"), r.get("code"), r.get("naam")) if x)[:60]
        if it["type"] == "grens" and it.get("opm"):
            return it["opm"][:60]
        return S.naam(it["type"])

    def poortlijst(self, i: str) -> list[dict]:
        return sorted((self.ports[p] for p in self.poorten[i]), key=lambda p: p["naam"])

    def bij(self, sheet: str, x: float, y: float, r: float, medium: str | None = None) -> list[tuple[float, dict]]:
        """leidingen binnen r mm van een punt, dichtstbij eerst"""
        ids = set()
        for i in range(math.floor((x - r) / CEL), math.floor((x + r) / CEL) + 1):
            for j in range(math.floor((y - r) / CEL), math.floor((y + r) / CEL) + 1):
                ids |= self._rooster.get((sheet, i, j), set())
        uit = []
        for i in ids:
            c = self.conns[i]
            if medium and c["medium"] != medium:
                continue
            d = lijnpunt(c["geom"], x, y)[0]
            if d <= r:
                uit.append((d, c))
        return sorted(uit, key=lambda t: (t[0], t[1]["id"]))

    def einden(self, sheet: str | None = None) -> list[dict]:
        src = (self.items[i] for i in self.per_sheet[sheet]) if sheet else self.items.values()
        return [i for i in src if i["type"] == "eind"]
