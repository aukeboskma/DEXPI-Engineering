"""Lokale webserver: de editor, de API en de AI-koppeling (MCP) in één proces, op hetzelfde open project."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import traceback
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__, bewerken, exporteren, herstel, inlezen, werklijst
from . import soorten as S
from .project import GEBRUIKER, Fout, Project

log = logging.getLogger("dexpi")
WEB = Path(__file__).parent / "web"
EXT = ".dexpiproj"


def standaard_map() -> Path:
    return Path(os.environ.get("DEXPI_MAP") or Path.home() / "DEXPI-projecten")


class App:
    def __init__(self, map_: Path | None = None):
        self.map = Path(map_ or standaard_map())
        self.map.mkdir(parents=True, exist_ok=True)
        self.p: Project | None = None
        self.voortgang: dict = {"bezig": False}
        self._richt = None

    @property
    def project(self) -> Project:
        if not self.p:
            raise Fout("Er is nog geen project open.")
        return self.p

    def lijst(self) -> list[dict]:
        return [{"naam": f.stem, "gewijzigd": f.stat().st_mtime, "mb": round(f.stat().st_size / 1e6, 1)} for f in sorted(self.map.glob("*" + EXT), key=lambda f: -f.stat().st_mtime)]

    def open(self, naam: str, nieuw: bool = False) -> Project:
        naam = naam.strip()
        if not re.fullmatch(r"[\w .()-]{1,80}", naam) or naam.startswith("."):
            raise Fout("Gebruik in de naam alleen letters, cijfers, spaties, punt en streepje.")
        pad = self.map / f"{naam}{EXT}"
        if nieuw == pad.exists():
            raise Fout("Er is al een project met deze naam." if nieuw else "Project niet gevonden.")
        if self.voortgang.get("bezig"):
            raise Fout("Wacht tot het inladen klaar is.")
        self.sluit()
        self.p = Project(pad)
        if nieuw:
            self.p.zet_meta("naam", naam)
        (self.map / "laatste.txt").write_text(naam, encoding="utf-8")
        return self.p

    def open_pad(self, pad: Path):
        self.sluit()
        self.map = pad.parent
        self.p = Project(pad)

    def open_laatste(self):
        with contextlib.suppress(Exception):
            self.open((self.map / "laatste.txt").read_text(encoding="utf-8"))

    def sluit(self):
        if self._richt:
            self._richt.cancel()
        if self.p:
            self.p.sluit()
            self.p = None

    # stroomrichting is afgeleid: kort na de laatste wijziging opnieuw uitrekenen
    def na_wijziging(self):
        if self._richt:
            self._richt.cancel()
        p = self.p

        def doe():
            with p.slot:
                if p.db and herstel.afleiden(p):
                    p.versie += 1
        self._richt = threading.Timer(.6, doe)
        self._richt.daemon = True
        self._richt.start()

    def doe(self, op, params, wie=GEBRUIKER, reden=""):
        if self.voortgang.get("bezig"):
            raise Fout("De tekeningen worden nu ingeladen. Probeer het zo nog eens.")
        r = bewerken.voer_uit(self.project, op, params, wie, reden)
        self.na_wijziging()
        return r

    def beoordeel(self, ids: list[int], goed: bool, wie=GEBRUIKER) -> dict:
        p, mis, n = self.project, [], 0
        with p.slot:
            for i in ids if goed else sorted(ids, reverse=True):
                c = p.op_change.get(int(i))
                if not c:
                    continue
                if goed:
                    if c["status"] == "nieuw":
                        p.status(c, "ok")
                        n += 1
                else:
                    try:
                        bewerken.terugdraaien(p, c["id"], wie)
                        n += 1
                    except Fout as e:
                        mis.append(f"#{c['id']}: {e}")
        if not goed:
            self.na_wijziging()
        if mis and not n:
            raise Fout(mis[0])
        return {"gedaan": n, "mislukt": mis}

    def start_inladen(self, map_: Path, tijdelijk: bool):
        p = self.project
        self.voortgang = {"bezig": True, "fase": "lezen", "klaar": 0, "totaal": 0, "naam": ""}

        def loop():
            try:
                paden = [f for f in sorted(map_.rglob("*")) if f.suffix.lower() == ".dxf"]
                r = inlezen.laad(p, paden, lambda **k: self.voortgang.update(k))
                self.voortgang = {"bezig": False, "resultaat": r}
            except Exception as e:
                log.error(traceback.format_exc())
                self.voortgang = {"bezig": False, "fout": f"{type(e).__name__}: {e}"}
            finally:
                p.versie += 1
                if tijdelijk:
                    shutil.rmtree(map_, ignore_errors=True)
        threading.Thread(target=loop, daemon=True).start()

    @property
    def ai_schrijven(self) -> bool:
        return self.project.meta.get("ai_schrijven", "1") == "1"


# ------------------------------------------------------------------ API
def maak(app: App, mcp=None, sleutel: str | None = None) -> Starlette:
    def api(f, methods=("GET",)):
        async def h(req: Request):
            try:
                body = await req.json() if req.method == "POST" and "json" in req.headers.get("content-type", "") else {}
                r = await asyncio.to_thread(f, req, body)
                return r if isinstance(r, Response) else JSONResponse(r)
            except Fout as e:
                return JSONResponse({"fout": str(e)}, 400)
            except Exception as e:
                log.error(traceback.format_exc())
                return JSONResponse({"fout": f"Onverwachte fout: {type(e).__name__}: {e}"}, 500)
        return h

    def status(req, b):
        r = {"versie_app": __version__, "map": str(app.map), "projecten": app.lijst(), "inladen": app.voortgang, "project": None}
        if app.p:
            p = app.p
            with p.slot:
                t = werklijst.telling(p)
                r["project"] = {"naam": p.pad.stem, "versie": p.versie, "ai_schrijven": app.ai_schrijven, "ongedaan": len(p.acties), "opnieuw": len(p.herdoe),
                                "tekeningen": [{**p.sheets[s], **t[s]} for s in sorted(p.sheets)], "ontbrekend": werklijst.ontbrekend(p),
                                "laatste_import": json.loads(p.meta.get("laatste_import", "null"))}
        return r

    def soorten(req, b):
        return {"types": {k: {"cat": v[0], "naam": v[2], "poorten": v[3]} for k, v in S.TYPES.items()}, "media": S.MEDIA, "kleur": S.KLEUR, "einden": bewerken.EINDSOORT, "intern": S.INTERN}

    def project(req, b):
        app.open(b.get("naam", ""), bool(b.get("nieuw")))
        return {"ok": True}

    def tekening(req, b):
        p, s = app.project, req.path_params["s"]
        with p.slot:
            if s not in p.sheets:
                raise Fout(f"Tekening {s} bestaat niet.")
            ids = p.per_sheet[s]
            naar = {}
            for i in ids:
                for c in p.aan[i]:
                    d = p.conns[c]
                    if not d["geom"]:
                        j = d["b"] if d["a"] == i else d["a"]
                        naar.setdefault(i, []).append({"id": c, "item": j, "sheet": p.items[j]["sheet"], "naam": p.label(j)})
            nieuw = {}
            for c in p.changes:
                if c["status"] == "nieuw" and c["sheet"] == s:
                    nieuw[c["id"]] = {k: c[k] for k in ("id", "wie", "op", "titel", "reden", "zeker", "plek")}
            return {"versie": p.versie, "kop": p.sheets[s], "items": [{**p.items[i], "wat": S.sensornaam(p.items[i].get("tag"), p.items[i].get("functies"))} if p.items[i]["type"] == "instrument" else p.items[i] for i in ids], "ports": [p.ports[q] for i in ids for q in p.poorten[i]],
                    "conns": [c for c in p.conns.values() if c["sheet"] == s], "naar": naar, "vlaggen": werklijst.vlaggen(p, s), "nieuw": list(nieuw.values())}

    def tekens(req, b):
        return Response(app.project.tekens(req.path_params["s"]), media_type="application/json", headers={"Cache-Control": "no-cache"})

    def werk(req, b):
        p, s, wat = app.project, req.query_params.get("sheet") or None, req.path_params["wat"]
        with p.slot:
            if wat == "einden":
                return werklijst.einden(p, s)
            if wat == "controle":
                return werklijst.controle(p, s)
            if wat == "kandidaten":
                return werklijst.kandidaten(p, req.query_params["eind"])
            if wat == "nakijken":
                return [{k: c[k] for k in ("id", "wie", "op", "sheet", "titel", "reden", "zeker", "plek", "tijd", "status")} for c in p.changes if c["status"] == "nieuw" and (not s or c["sheet"] == s)]
            if wat == "logboek":
                wie, n = req.query_params.get("wie"), int(req.query_params.get("n", 300))
                l = [c for c in reversed(p.changes) if (not s or c["sheet"] == s) and (not wie or (c["wie"] != "auto" if wie == "mensen" else c["wie"] == wie))]
                return [{k: c[k] for k in ("id", "wie", "op", "sheet", "titel", "reden", "zeker", "plek", "tijd", "status")} for c in l[:n]]
            if wat == "zoek":
                q = req.query_params.get("q", "").strip().lower()
                hit = [i for i in p.items.values() if q and (q in (i.get("tag") or "").lower() or q in (i.get("opm") or "").lower() or i["type"] == "verwijzing" and q in p.label(i["id"]).lower())]
                hit.sort(key=lambda i: (not (i.get("tag") or "").lower().startswith(q), i.get("tag") or "~", i["sheet"]))
                return [{"id": i["id"], "sheet": i["sheet"], "naam": p.label(i["id"]), "soort": S.naam(i["type"])} for i in hit[:60]]
        raise Fout("Onbekend.")

    def doe(req, b):
        c = app.doe(b.get("op", ""), b.get("params") or {})
        return {k: c.get(k) for k in ("id", "titel", "sheet", "plek", "item", "leiding")}

    def stap(req, b):
        c = (bewerken.ongedaan if req.path_params["r"] == "ongedaan" else bewerken.opnieuw)(app.project)
        app.na_wijziging()
        return {k: c.get(k) for k in ("id", "titel", "sheet", "plek", "status")}

    def beoordeel(req, b):
        return app.beoordeel(b.get("ids") or [], bool(b.get("goed")))

    def klopt(req, b):
        """melding uit 'controle' die in orde is niet meer tonen"""
        p = app.project
        with p.slot, p.wijziging(GEBRUIKER, "klopt", titel=f"{p.label(b['item'])}: melding is in orde", sheet=p.item(b["item"])["sheet"], params=b) as c:
            p.pas("items", b["item"], gezien=1)
        p.acties.append(("w", c["id"]))
        return {"ok": True}

    async def inladen(req: Request):
        try:
            if app.voortgang.get("bezig"):
                raise Fout("Er wordt al ingeladen.")
            app.project
            if "json" in req.headers.get("content-type", ""):
                m = Path((await req.json()).get("map", "").strip().strip('"'))
                if not m.is_dir():
                    raise Fout("Die map bestaat niet op deze computer.")
                if not any(f.suffix.lower() == ".dxf" for f in m.rglob("*")):
                    raise Fout("In die map staan geen DXF-bestanden.")
                app.start_inladen(m, False)
                return JSONResponse({"ok": True})
            tmp = Path(tempfile.mkdtemp(prefix="dexpi-"))
            n = 0
            async with req.form(max_files=2000, max_fields=10) as form:
                for k, f in enumerate(form.getlist("bestanden")):
                    naam = Path(str(f.filename).replace("\\", "/")).name
                    if not naam.lower().endswith(".dxf"):
                        continue
                    d = tmp / str(k)  # eigen mapje: dezelfde naam uit twee mappen mag
                    d.mkdir()
                    with open(d / naam, "wb") as uit:
                        while blok := await f.read(1 << 20):
                            uit.write(blok)
                    n += 1
            if not n:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Fout("Hier zaten geen DXF-bestanden bij. Sla DWG's eerst op als DXF.")
            app.start_inladen(tmp, True)
            return JSONResponse({"ok": True, "aantal": n})
        except Fout as e:
            return JSONResponse({"fout": str(e)}, 400)

    async def versie(req: Request):
        """wacht tot er iets verandert (ook door de AI), hooguit 20 seconden"""
        v = req.query_params.get("v", "")
        for _ in range(50):
            nu = f"{app.p.pad.stem if app.p else ''}:{app.p.versie if app.p else 0}:{json.dumps({k: x for k, x in app.voortgang.items() if k != 'resultaat'})}"
            if nu != v or await req.is_disconnected():
                break
            await asyncio.sleep(.4)
        return JSONResponse({"v": nu, "inladen": app.voortgang})

    def instelling(req, b):
        app.project.zet_meta("ai_schrijven", "1" if b.get("ai_schrijven") else "0")
        app.project.versie += 1
        return {"ok": True}

    def tekening_weg(req, b):
        if app.voortgang.get("bezig"):
            raise Fout("Wacht tot het inladen klaar is.")
        p = app.project
        with p.slot:
            p.wis_sheet(b["sheet"])
            p.vergeet({c["id"] for c in p.changes if c["sheet"] == b["sheet"]})
            inlezen.koppelen(p)
        app.na_wijziging()
        return {"ok": True}

    def exporteer(req, b):
        return exporteren.alles(app.project, app.map / f"{app.project.pad.stem} export")

    def download(req, b):
        f = app.map / f"{app.project.pad.stem} export" / Path(req.path_params["f"]).name
        if not f.is_file():
            raise Fout("Bestand bestaat niet; exporteer eerst.")
        return FileResponse(f, filename=f.name)

    def backup(req, b):
        d = app.map / "kopieën"
        d.mkdir(exist_ok=True)
        import datetime as dt
        f = d / f"{app.project.pad.stem} {dt.datetime.now():%Y-%m-%d %H.%M.%S}{EXT}"
        app.project.kopie(f)
        return {"bestand": str(f)}

    def mcp_info(req, b):
        from .mcp_tools import instructie
        return instructie(str(req.url_for("start")).rstrip("/"), app.p.pad if app.p else None, sleutel)

    async def start(req):
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    P = ("POST",)
    routes = [Route("/", start, name="start"), Route("/api/status", api(status)), Route("/api/soorten", api(soorten)), Route("/api/project", api(project), methods=P),
              Route("/api/tekening/{s}", api(tekening)), Route("/api/tekens/{s}", api(tekens)), Route("/api/werk/{wat}", api(werk)), Route("/api/doe", api(doe), methods=P),
              Route("/api/stap/{r}", api(stap), methods=P), Route("/api/beoordeel", api(beoordeel), methods=P), Route("/api/klopt", api(klopt), methods=P), Route("/api/inladen", inladen, methods=P),
              Route("/api/versie", versie), Route("/api/instelling", api(instelling), methods=P), Route("/api/tekening_weg", api(tekening_weg), methods=P),
              Route("/api/export", api(exporteer), methods=P), Route("/api/download/{f}", api(download)), Route("/api/kopie", api(backup), methods=P), Route("/api/mcp", api(mcp_info)),
              Mount("/web", StaticFiles(directory=WEB))]
    life = None
    if mcp:
        sub = mcp.streamable_http_app(streamable_http_path="/mcp", **_mcp_veilig())
        routes += sub.routes

        @contextlib.asynccontextmanager
        async def life(_):
            async with mcp.session_manager.run():
                yield
            app.sluit()
    return Bewaker(Starlette(routes=routes, lifespan=life), sleutel)


def _mcp_veilig() -> dict:
    # Host/Origin controleert Bewaker zelf, voor alles tegelijk
    from mcp.server.transport_security import TransportSecuritySettings
    return {"transport_security": TransportSecuritySettings(enable_dns_rebinding_protection=False), "stateless_http": True, "json_response": True}


class Bewaker:
    """Alleen deze computer mag erbij. Met een sleutel mag een AI op een andere computer bij /mcp, en verder nergens bij."""
    LOKAAL = {"127.0.0.1", "localhost", "[::1]", "::1"}

    def __init__(self, app, sleutel=None):
        self.app, self.sleutel = app, sleutel

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        kaal = lambda s: re.sub(r":\d+$", "", s)
        bron = (scope.get("client") or ("",))[0]
        lokaal = bron in ("127.0.0.1", "::1", "testclient") and kaal(h.get("host", "")) in self.LOKAAL
        org = h.get("origin")
        if org and kaal(re.sub(r"^https?://", "", org)) not in self.LOKAAL:
            lokaal = False
        if not lokaal:
            ok = self.sleutel and scope["path"].rstrip("/") == "/mcp" and secrets.compare_digest(h.get("authorization", "").encode(), f"Bearer {self.sleutel}".encode())
            if not ok:
                return await JSONResponse({"fout": "Geen toegang vanaf deze computer."}, 403)(scope, receive, send)
        await self.app(scope, receive, send)
