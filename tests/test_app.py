"""Tests op een zelfgemaakte tekening; er zit geen fabrieksdata in de repository."""
import asyncio
import collections
import json
import shutil

import ezdxf
import pytest

from dexpi_engineering import soorten as S
from dexpi_engineering import bewerken, exporteren, inlezen, werklijst
from dexpi_engineering.mcp_tools import maak as maak_mcp
from dexpi_engineering.project import Fout, Project
from dexpi_engineering.server import App, Bewaker, maak


def dxf(pad, code="A01", naar="9002", extra=False, verschuif=0.0):
    d = ezdxf.new()
    for n in ("CP_Process", "CP_CIP", "CP_Item"):
        d.layers.add(n)
    b = d.blocks.new("FK0018")  # vlinderklep 5 x 5
    b.add_lwpolyline([(-2.5, -2.5), (2.5, -2.5), (2.5, 2.5), (-2.5, 2.5)], close=True)
    b = d.blocks.new("FE0085")  # afvoer
    b.add_lwpolyline([(-2, 0), (0, -3), (2, 0)])
    m = d.modelspace()
    L = lambda laag, *p: m.add_lwpolyline(p, dxfattribs={"layer": laag})
    L("CP_Process", (0, 0), (47.5, 0))            # leiding naar klep
    m.add_blockref("FK0018", (50, 0))
    m.add_text("PV900101", height=2.5, dxfattribs={"layer": "CP_Item", "insert": (46, 5)})
    L("CP_Process", (52.5, 0), (78, 0))           # onderbreking waar de CIP-leiding kruist
    L("CP_Process", (82, 0), (120, 0))
    L("CP_CIP", (80, -30), (80, 30))
    L("CP_Process", (30, 0.4), (30, 20))          # T-stuk dat net niet aansluit
    L("CP_Process", (100, 0), (100, -10 + verschuif))  # recht boven een afvoer
    m.add_blockref("FE0085", (100, -14))
    if extra:
        L("CP_Process", (0, 40), (20, 40))
    d.saveas(pad)


@pytest.fixture
def p(tmp_path):
    dxf(tmp_path / "9001_Proef_Rev1.dxf")
    q = Project(tmp_path / "t.dexpiproj")
    inlezen.laad(q, [tmp_path / "9001_Proef_Rev1.dxf"])
    yield q
    q.sluit()


def heel(p):
    """verwijzingen in het model kloppen"""
    for c in p.conns.values():
        for e in "ab":
            assert c[e] in p.items, c
            if p.items[c[e]]["type"] not in ("knoop", "eind", "grens", "instrument"):
                assert f"{c[e]}|{c[e + 'p']}" in p.ports, c
    for i in p.items.values():
        n = sum(2 if p.conns[c]["a"] == p.conns[c]["b"] else 1 for c in p.aan[i["id"]])
        if i["type"] == "eind":
            assert n == 1, i
        if i["type"] == "knoop":
            assert n >= 2, i


def stand(p):
    from dexpi_engineering.project import _kaal
    return {t: {k: _kaal(t, v) for k, v in getattr(p, t).items()} for t in ("items", "ports", "conns")}


def test_inladen_en_herstel(p):
    heel(p)
    assert p.item("PV900101")["type"] == "vlinder"
    # leidingen zitten precies op de rand van de klep, zonder speling
    assert {q["naam"]: (q["x"], q["y"]) for q in p.poortlijst(p.item("PV900101")["id"])} == {"L": (47.5, 0), "R": (52.5, 0)}
    ops = {c["op"] for c in p.changes}
    assert {"onderbreking", "t_stuk", "afvoer"} & ops == {"onderbreking", "t_stuk", "afvoer"} or {"onderbreking", "t_stuk", "onderdeel"} <= ops
    assert all(c["reden"] and c["zeker"] and c["plek"] for c in p.changes)
    # over: begin, einde, uiteinde T-stuk en de twee einden van de CIP-leiding
    assert len(p.einden("9001")) == 5
    r = werklijst.route(p, "PV900101", next(i["id"] for i in p.items.values() if i["type"] == "afvoer"))
    assert [s["naam"] for s in r] == ["PV900101", "Afvoer"]


def test_elke_reparatie_los_terug(p):
    voor = stand(p)
    for c in [c for c in p.changes if c["wie"] == "auto"][::-1]:
        bewerken.terugdraaien(p, c["id"])
        heel(p)
    assert len(p.einden()) > 5
    while p.acties:
        bewerken.ongedaan(p)
        heel(p)
    assert stand(p) == voor


def test_bewerkingen_en_ongedaan(p):
    begin = stand(p)
    e = sorted(i["id"] for i in p.einden("9001"))
    k = p.item("PV900101")["id"]
    W = "jij"
    D = lambda op, **q: bewerken.voer_uit(p, op, q, W)
    D("nieuw_onderdeel", sheet="9001", type="pomp", x=65, y=0, tag="PU900101"); heel(p)
    assert len([q for q in p.poortlijst(p.item("PU900101")["id"]) if not q["vrij"]]) == 2
    D("verwijder_onderdeel", item="PU900101", doorverbinden=True); heel(p)
    D("verbind", van={"item": e[0]}, naar={"item": e[1]}); heel(p)
    D("einde", eind=e[2], soort="aftap"); heel(p)
    D("heropen_einde", eind=e[2]); heel(p)
    c = next(c for c in p.conns.values() if c["a"] == k or c["b"] == k)
    m = c["geom"][0], c["geom"][-1]
    D("knip", leiding=c["id"], x=(m[0][0] + m[1][0]) / 2, y=(m[0][1] + m[1][1]) / 2); heel(p)
    D("poort_toevoegen", item=k, naam="X", x=50, y=2.5); heel(p)
    D("poort_hernoemen", item=k, oud="X", nieuw="Y"); heel(p)
    D("standen", item=k, standen={"open": [["Y", "L"]]}); heel(p)
    D("verbind", van={"item": k, "poort": "Y"}, naar={"item": e[3]}); heel(p)
    with pytest.raises(Fout):
        D("poort_verwijderen", item=k, naam="Y")
    D("wijzig", item=k, type="mixproof"); heel(p)
    assert {"B-L", "B-R", "O-L", "O-R"} <= {q["naam"] for q in p.poortlijst(k)}
    D("wijzig", item=k, tag="PV900199")
    with pytest.raises(Fout):
        D("wijzig", item=k, type="onzin")
    c = next(c for c in p.conns.values() if c["medium"] == "cip")
    D("leiding", leiding=c["id"], medium="water", richting=1, dn="DN50")
    c = next(c for c in p.conns.values() if c["a"] == k or c["b"] == k)
    D("aansluiting_verplaatsen", leiding=c["id"], kant="a" if c["a"] == k else "b", naar={"item": e[4]} if e[4] in p.items else {"item": k, "poort": "O-R"}); heel(p)
    D("verwijder_onderdeel", item=k); heel(p)
    eind, n = stand(p), len(p.acties)
    for _ in range(n):
        bewerken.ongedaan(p); heel(p)
    assert stand(p) == begin
    for _ in range(n):
        bewerken.opnieuw(p); heel(p)
    assert stand(p) == eind


def test_opslaan_is_definitief(p, tmp_path):
    k = p.item("PV900101")["id"]
    bewerken.voer_uit(p, "wijzig", {"item": k, "tag": "PV900111"}, "jij")
    voor = stand(p)
    with pytest.raises(Fout):
        Project(tmp_path / "t.dexpiproj")  # twee keer tegelijk mag niet
    for x in ("", "-wal"):  # stand op schijf op dit moment, alsof de stroom uitvalt
        shutil.copy(tmp_path / f"t.dexpiproj{x}", tmp_path / f"u.dexpiproj{x}")
    q = Project(tmp_path / "u.dexpiproj")
    assert stand(q) == voor and q.acties
    bewerken.ongedaan(q)
    assert q.items[k]["tag"] == "PV900101"
    q.sluit()


def test_nieuwe_revisie_houdt_eigen_werk(p, tmp_path):
    fout = next(c for c in p.changes if c["op"] == "t_stuk")
    bewerken.terugdraaien(p, fout["id"])
    k = p.item("PV900101")["id"]
    bewerken.voer_uit(p, "wijzig", {"item": k, "tag": "PV900111"}, "jij")
    bewerken.voer_uit(p, "einde", {"eind": p.einden("9001")[0]["id"], "soort": "aftap"}, "AI", "test reden")
    dxf(tmp_path / "9001_Proef_Rev2.dxf", extra=True)
    r = inlezen.laad(p, [tmp_path / "9001_Proef_Rev1.dxf", tmp_path / "9001_Proef_Rev2.dxf"])
    assert len(r["overgeslagen"]) == 1 and p.sheets["9001"]["rev"] == 2 and not r["niet_overgenomen"]
    heel(p)
    assert p.items[k]["tag"] == "PV900111"
    assert next(c for c in p.changes if c["op"] == "t_stuk" and c["titel"] == fout["titel"])["status"] == "terug"
    assert sum(1 for c in p.changes if c["wie"] == "AI") == 1
    assert inlezen.laad(p, [tmp_path / "9001_Proef_Rev1.dxf"])["tekeningen"] == []


def test_kapot_bestand_houdt_rest_niet_tegen(p, tmp_path):
    (tmp_path / "9003_Kapot_Rev1.dxf").write_text("dit is geen dxf")
    dxf(tmp_path / "9002_Goed_Rev1.dxf")
    r = inlezen.laad(p, [tmp_path / "9003_Kapot_Rev1.dxf", tmp_path / "9002_Goed_Rev1.dxf"])
    assert r["tekeningen"] == ["9002"] and len(r["mislukt"]) == 1


def test_export_geldig(p, tmp_path):
    r = exporteren.alles(p, tmp_path / "uit")
    assert r["goed"], r["fouten"]
    assert "fabriek.dexpi.xml" in r["bestanden"]


def test_ai_leest_en_schrijft(p, tmp_path):
    app = App(tmp_path)
    app.p = p
    m = maak_mcp(app, "Qwen")

    async def loop():
        from mcp import Client
        async with Client(m) as c:
            async def roep(n, **a):
                r = await c.call_tool(n, a)
                return r.content[0] if r.content[0].type == "image" else json.loads(r.content[0].text)
            namen = {t.name for t in (await c.list_tools()).tools}
            assert {"overzicht", "open_einden", "verbind", "draai_terug"} <= namen
            assert (await roep("overzicht"))["tekeningen"][0]["open_einden"] == 5
            e = (await roep("open_einden", tekening="9001"))["einden"]
            assert "fout" in await roep("verbind", van={"item": e[0]["einde"]}, naar={"item": e[1]["einde"]}, reden="")
            g = await roep("verbind", van={"item": e[0]["einde"]}, naar={"item": e[1]["einde"]}, reden="proef: horen bij elkaar")
            assert g["open_einden_op_tekening"] == 3
            w = p.op_change[g["wijziging"]]
            assert w["wie"] == "AI: Qwen" and w["status"] == "nieuw"
            assert "gedaan" in await roep("draai_terug", wijziging=g["wijziging"], reden="toch niet goed")
            bewerken.voer_uit(p, "wijzig", {"item": "PV900101", "opm": "x"}, "jij")
            assert "fout" in await roep("draai_terug", wijziging=p.changes[-1]["id"], reden="mag niet")
            assert (await roep("plaatje_van", tekening="9001")).type == "image"
            p.zet_meta("ai_schrijven", "0")
            assert "alleen lezen" in (await roep("sluit_einde", einde=e[0]["einde"], soort="aftap", reden="proef proef"))["fout"]
    asyncio.run(loop())


def test_alleen_lokaal(tmp_path):
    from starlette.testclient import TestClient
    app = App(tmp_path)
    c = TestClient(maak(app, None, "geheim"), base_url="http://127.0.0.1")
    assert c.get("/api/status").status_code == 200
    assert c.get("/api/status", headers={"host": "boos.example"}).status_code == 403
    assert c.get("/api/status", headers={"origin": "http://boos.example"}).status_code == 403
    assert c.post("/api/project", json={"naam": "../x", "nieuw": True}).status_code == 400
    ver = TestClient(maak(app, None, "geheim"), base_url="http://127.0.0.1", client=("10.0.0.5", 1))
    assert ver.get("/api/status", headers={"authorization": "Bearer geheim"}).status_code == 403
    assert ver.get("/mcp", headers={"authorization": "Bearer geheim"}).status_code == 404  # mag erlangs; hier draait geen MCP
    assert ver.get("/mcp").status_code == 403


def test_blok_met_tanknaam_is_tank():
    from dexpi_engineering.soorten import herken
    assert herken("TA900100", {}) == herken("Voorbeeldtank 100L", {}) == "tank"
    assert herken("Tankwagen", {}) != "tank"


def test_regelklep_met_bolle_kop(tmp_path):
    d = ezdxf.new()
    for n in ("CP_Process", "CP_Electric", "CP_Item", "Leverancier - Tagnaam"):
        d.layers.add(n)
    huis = lambda b: b.add_lwpolyline([(-2.5, -2.5), (2.5, -2.5), (2.5, 5), (-2.5, 5)], close=True)
    huis(d.blocks.new("VALREGS"))
    d.blocks.new("VALACTM").add_lwpolyline([(-2.5, 0), (2.5, 0), (0, 2.5)], close=True)
    b = d.blocks.new("FK0063")  # huis en kop in één blok
    huis(b)
    b.add_line((0, 5), (0, 7.5))
    b.add_lwpolyline([(-2.5, 7.5), (2.5, 7.5), (0, 10)], close=True)
    m = d.modelspace()
    for x, blok, tag, laag in ((50, "VALREGS", "CV900101", "CP_Item"), (150, "FK0063", "CV 900102", "Leverancier - Tagnaam")):
        m.add_blockref(blok, (x, 0))
        m.add_lwpolyline([(x - 40, 0), (x - 2.5, 0)], dxfattribs={"layer": "CP_Process"})
        m.add_lwpolyline([(x + 2.5, 0), (x + 40, 0)], dxfattribs={"layer": "CP_Process"})
        m.add_lwpolyline([(x - 20, 8.75), (x - 2.5, 8.75)], dxfattribs={"layer": "CP_Electric"})
        m.add_text(tag, height=2.5, dxfattribs={"layer": laag, "insert": (x - 6, 14)})
    m.add_blockref("VALACTM", (50, 7.5))
    d.saveas(tmp_path / "9005_Regelklep_Rev1.dxf")
    p = Project()
    M = inlezen.verwerk({"pad": str(tmp_path / "9005_Regelklep_Rev1.dxf"), "nr": "9005", "titel": "x", "rev": 1, "naam": "x"}, {})
    assert "fout" not in M, M
    p.laad_sheet(M["kop"], M["items"], M["ports"], M["conns"], [], b"{}")
    for tag in ("CV900101", "CV900102"):
        k = p.item(tag)
        assert k["type"] == "regelklep"
        assert {q["naam"]: q["medium"] for q in p.poortlijst(k["id"])} == {"L": "product", "R": "product", "ACT": "signaal"}
        from dexpi_engineering.soorten import vak
        assert vak(k)[1] <= -9.9  # bolle kop hoort bij het onderdeel, dus ook aan te klikken


def test_tankdak_en_monstername(tmp_path):
    d = ezdxf.new()
    for n in ("CP_Process", "CP_CIP", "CP_Item"):
        d.layers.add(n)
    vak = lambda naam, x0, y0, x1, y1: d.blocks.new(naam).add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True)
    vak("FJ0200", -25, 0, 25, 60)
    vak("FE0005", -2.5, -1.5, 2.5, 1.5)
    vak("Ontluchting", -5, -5, 5, 5)
    vak("Septum", -4, -.6, 4, .6)
    vak("FG0007", -1.8, -1.8, 1.8, 1.8)
    m = d.modelspace()
    m.add_blockref("FJ0200", (0, 0))
    m.add_blockref("FE0005", (0, 50))  # sproeibol binnenin
    L = lambda laag, *p: m.add_lwpolyline(p, dxfattribs={"layer": laag})
    L("CP_CIP", (0, 50), (0, 80))  # loopt binnenin door tot de sproeibol
    L("CP_Process", (-3.7, 62.5), (0, 65), (3.7, 62.5))  # dakje: geen leiding
    m.add_blockref("Ontluchting", (0, 95))
    L("CP_CIP", (0, 80), (-20, 80))
    for x in (-2.3, 2.3):  # twee wanden van één ontluchtingspijp
        L("CP_CIP", (x, 60), (x, 79.9))
        L("CP_CIP", (x, 79.9), (x, 90))
    m.add_blockref("Septum", (34, 20))
    m.add_blockref("FG0007", (27, 20))
    L("CP_Process", (40, 0), (40, 45))  # leiding ligt dichterbij, maar de flens wijst naar de tank
    m.add_text("MN900111", height=2.5, dxfattribs={"layer": "CP_Item", "insert": (30, 24)})
    d.saveas(tmp_path / "9006_Tank_Rev1.dxf")
    M = inlezen.verwerk({"pad": str(tmp_path / "9006_Tank_Rev1.dxf"), "nr": "9006", "titel": "x", "rev": 1, "naam": "x"}, {})
    assert "fout" not in M, M
    p = Project()
    p.laad_sheet(M["kop"], M["items"], M["ports"], M["conns"], [], b"{}")
    heel(p)
    tank = next(i for i in p.items.values() if i["type"] == "tank")
    assert {q["naam"]: q["medium"] for q in p.poortlijst(tank["id"])} == {"CIP": "cip", "ONTL": "overig", "R": "product"}
    assert next(i for i in p.items.values() if i["blok"] == "FE0005")["type"] == "sproeier"
    k = p.item("MN900111")
    assert k["type"] == "monsterpunt"
    c = p.conns[next(iter(p.aan[k["id"]]))]
    assert tank["id"] in (c["a"], c["b"])


def test_sensoren(tmp_path):
    from dexpi_engineering.soorten import sensornaam
    assert sensornaam("LSHH900105") == "Niveauschakelaar hoog-hoog"
    assert sensornaam("TE900108") == "Temperatuurmeting" and sensornaam("PT900101") == "Drukmeting"
    d = ezdxf.new()
    for n in ("CP_Process", "CP_Item"):
        d.layers.add(n)
    vak = lambda naam, x, y: d.blocks.new(naam).add_lwpolyline([(-x, -y), (x, -y), (x, y), (-x, y)], close=True)
    vak("FJ0200", 25, 30)
    vak("FK0018", 2.5, 2.5)
    b = d.blocks.new("Instr1_3.13_1.75")
    b.add_circle((0, 0), 3.13)
    m = d.modelspace()
    m.add_blockref("FJ0200", (0, 30))
    m.add_text("TA900100", height=2.5, dxfattribs={"layer": "CP_Item", "insert": (-5, 30)})
    m.add_lwpolyline([(60, 0), (97.5, 0)], dxfattribs={"layer": "CP_Process"})
    m.add_lwpolyline([(102.5, 0), (140, 0)], dxfattribs={"layer": "CP_Process"})
    m.add_blockref("FK0018", (100, 0))
    m.add_text("HV900150", height=2.5, dxfattribs={"layer": "CP_Item", "insert": (97, 5)})
    for x, y, tag in ((30, 50, "LSHH900105"), (50, 20, "LT900107"), (112, 12, "BS900150"), (125, 5, "FT900160")):
        m.add_blockref("Instr1_3.13_1.75", (x, y)).add_attrib("CTEXT", {"LSHH": "LSH"}.get(tag[:-6], tag[:-6]), (x, y))
        m.add_text(tag, height=2.5, dxfattribs={"layer": "CP_Item", "insert": (x + 4, y)})
    d.saveas(tmp_path / "9007_Sensor_Rev1.dxf")
    p = Project(tmp_path / "s.dexpiproj")
    r = inlezen.laad(p, [tmp_path / "9007_Sensor_Rev1.dxf"])
    assert not r["mislukt"], r
    tank, klep = p.item("TA900100")["id"], p.item("HV900150")["id"]
    assert p.item("LSHH900105")["meet"] == tank   # staat ernaast
    assert p.item("LT900107")["meet"] == tank     # verder weg, maar het nummer past
    assert p.item("BS900150")["meet"] == klep     # zelfde nummer
    assert p.item("FT900160")["meet_xy"][1] == 0  # op de leiding
    assert [s["naam"] for s in werklijst.sensoren(p, tank)] == ["LSHH900105", "LT900107"]
    voor = stand(p)
    bewerken.voer_uit(p, "koppel_sensor", {"sensor": "LT900107"}, "jij")
    assert not p.item("LT900107")["meet"]
    assert any(c["soort"] == "Sensor niet gekoppeld" for c in werklijst.controle(p))
    bewerken.voer_uit(p, "koppel_sensor", {"sensor": "LT900107", "naar": {"item": "HV900150"}}, "AI", "proef")
    bewerken.voer_uit(p, "verwijder_onderdeel", {"item": klep}, "jij")
    assert not p.item("LT900107")["meet"] and not p.item("BS900150")["meet"]
    heel(p)
    bewerken.ongedaan(p)
    assert p.item("BS900150")["meet"] == klep
    with pytest.raises(Fout):
        bewerken.voer_uit(p, "koppel_sensor", {"sensor": "TA900100", "naar": {"item": klep}}, "jij")
    r = exporteren.alles(p, tmp_path / "uit")
    assert r["goed"], r["fouten"]
    assert "LSHH900105;Niveauschakelaar hoog-hoog;TA900100" in (tmp_path / "uit" / "sensoren.csv").read_text(encoding="utf-8-sig")


def test_signaal_loopt_over_meethuis_en_maakt_t_stuk(tmp_path):
    d = ezdxf.new()
    for n in ("CP_Process", "CP_Electric", "CP_Item"):
        d.layers.add(n)
    b = d.blocks.new("Varivent")
    b.add_lwpolyline([(-2.5, -2.5), (2.5, -2.5), (2.5, 2.5), (-2.5, 2.5)], close=True)
    m = d.modelspace()
    m.add_blockref("Varivent", (50, 0))
    L = lambda laag, *p: m.add_lwpolyline(p, dxfattribs={"layer": laag})
    L("CP_Process", (50, 30), (50, 2.5))
    L("CP_Process", (50, -2.5), (50, -30))
    L("CP_Electric", (3, 2.5), (47.5, 2.5))   # onderbroken bij het meethuis
    L("CP_Electric", (52.5, 2.5), (90, 2.5))
    L("CP_Electric", (0, -30), (0, 30))       # signaal stopt 3 mm voor deze lijn
    d.saveas(tmp_path / "9008_Signaal_Rev1.dxf")
    p = Project(tmp_path / "g.dexpiproj")
    assert not inlezen.laad(p, [tmp_path / "9008_Signaal_Rev1.dxf"])["mislukt"]
    heel(p)
    huis = next(i["id"] for i in p.items.values() if i["type"] == "meethuis")
    assert {q["medium"] for q in p.poortlijst(huis)} == {"product"}
    sig = [c for c in p.conns.values() if c["medium"] == "signaal"]
    T = [i for i in p.items.values() if i["type"] == "knoop" and len(p.aan[i["id"]]) == 3]
    assert len(T) == 1 and abs(T[0]["bb"][0]) < .1
    with pytest.raises(Fout):
        bewerken.voer_uit(p, "verbind", {"van": {"leiding": sig[0]["id"]}, "naar": {"item": huis}, "medium": "signaal"}, "jij")


def test_medium_ontluchting_en_vlagtekst(tmp_path):
    from dexpi_engineering import herstel
    d = ezdxf.new()
    for n in ("CP_Process", "CP_Service"):
        d.layers.add(n)
    b = d.blocks.new("FK0018")
    b.add_lwpolyline([(-2.5, -2.5), (2.5, -2.5), (2.5, 2.5), (-2.5, 2.5)], close=True)
    vlag = next(n for n, t in S.BLOK.items() if t == "verwijzing")
    d.blocks.new(vlag).add_lwpolyline([(0, -5), (40, -5), (40, 5), (0, 5)], close=True)
    m = d.modelspace()
    L = lambda laag, *p: m.add_lwpolyline(p, dxfattribs={"layer": laag})
    m.add_blockref(vlag, (200, 0)).add_attrib("OMSCHRIJVING", "Proceswater", (202, 1), dxfattribs={"height": 2.5})
    L("CP_Service", (0, 0), (97.5, 0))
    m.add_blockref("FK0018", (100, 0))
    L("CP_Service", (102.5, 0), (200, 0))
    # leiding naar buiten onder een dakje
    L("CP_Service", (300, 0), (300, 60))
    L("0", (295, 60), (300, 62.5))
    L("0", (300, 62.5), (305, 60))
    # productleiding die voor een deel ook op de servicelaag ligt, met een kruising ertussen
    L("CP_Process", (400, 0), (400, 40))
    L("CP_Process", (400, 45), (400, 100))
    L("CP_Service", (400, 45), (400, 80))
    L("CP_Service", (380, 42.5), (420, 42.5))
    pad = tmp_path / "9008_Medium_Rev1.dxf"
    d.saveas(pad)
    p = Project(tmp_path / "m.dexpiproj")
    r = inlezen.laad(p, [pad])
    assert not r["mislukt"], r
    heel(p)
    bij = lambda x, y: p.bij("9008", x, y, .5)[0][1]
    # tekst van de vlag is zichtbaar en bepaalt het medium, ook achter de klep
    assert "Proceswater" in [t[4] for t in json.loads(p.tekens("9008"))["teksten"]]
    assert bij(150, 0)["medium"] == bij(50, 0)["medium"] == "proceswater"
    # dakje = ontluchting, en dus geen open einde
    v = next(i for i in p.items.values() if i["type"] == "ontluchting")
    assert len(p.aan[v["id"]]) == 1 and bij(300, -30)["medium"] == "ontluchting"
    assert not [i for i in p.einden() if i["bb"][0] == 300 and i["bb"][1] < -50]
    # de productleiding loopt door; het kruisende stuk zonder bewijs blijft onbekend
    assert {bij(400, -y)["medium"] for y in (20, 44, 60, 90)} == {"product"}
    assert bij(385, -42.5)["medium"] == "service"
    # zelf gezet medium blijft staan en gaat door naar wat eraan vastzit; terugdraaien werkt gewoon
    n = bewerken.voer_uit(p, "leiding", {"leiding": bij(150, 0)["id"], "medium": "ijswater"}, "ik")
    herstel.afleiden(p)
    assert bij(150, 0)["medium"] == bij(50, 0)["medium"] == "ijswater"
    p.terug(p.op_change[n["id"]])
    herstel.afleiden(p)
    assert bij(150, 0)["medium"] == bij(50, 0)["medium"] == "proceswater"


def test_verplaatste_leiding_wordt_niet_overschreven(tmp_path):
    pad = tmp_path / "9001_Proef_Rev1.dxf"
    dxf(pad)
    p = Project(tmp_path / "v.dexpiproj")
    inlezen.laad(p, [pad])
    def d(op, **q):
        n = bewerken.voer_uit(p, op, q, "ik")
        t = "items" if op == "nieuw_onderdeel" else "conns"
        return next(r[1] for r in p.rijen(p.op_change[n["id"]]) if r[0] == t and r[3] and (t == "conns" or r[3]["type"] == "vlinder"))
    a, b, c = (d("nieuw_onderdeel", sheet="9001", type="vlinder", x=300 + 40 * n, y=300, b=5, h=5) for n in range(3))
    poort = lambda i: {"item": i, "poort": p.poortlijst(i)[0]["naam"]} if p.poortlijst(i) else {"item": i}
    eerste = d("verbind", van=poort(a), naar=poort(b))
    van = {"item": p.conns[eerste]["a"], "poort": p.conns[eerste]["ap"]}
    naar = {"item": p.conns[eerste]["b"], "poort": p.conns[eerste]["bp"]}
    bewerken.voer_uit(p, "aansluiting_verplaatsen", {"leiding": eerste, "kant": "b", "naar": poort(c)}, "ik")
    tweede = d("verbind", van=van, naar=naar)
    assert tweede != eerste and p.conns[eerste]["b"] == c and p.conns[tweede]["b"] == b
    heel(p)


def test_lekbak(tmp_path):
    d = ezdxf.new()
    d.layers.add("CP_Process")
    b = d.blocks.new("OnPage Connector")
    b.add_lwpolyline([(0, 0), (3, -3), (0, -6), (-3, -3)], close=True)
    m = d.modelspace()
    L = lambda laag, *p: m.add_lwpolyline(p, dxfattribs={"layer": laag})
    # twee bakken op de productlaag en één met dunne lijnen; achter de eerste loopt een leiding langs
    for laag, x in (("CP_Process", 0), ("CP_Process", 100), ("0", 200)):
        L(laag, (x, 6), (x, 0), (x + 40, 0), (x + 40, 6))
        L(laag, (x + 30, 0), (x + 30, -6))
        m.add_blockref("OnPage Connector", (x + 30, -6))
    L("CP_Process", (10, 40), (10, -40))
    # een gewone leiding in U-vorm met een aftakking is geen lekbak
    L("CP_Process", (300, 6), (300, 0), (340, 0), (340, 6))
    L("CP_Process", (320, 0), (320, -30))
    pad = tmp_path / "9009_Lekbak_Rev1.dxf"
    d.saveas(pad)
    p = Project(tmp_path / "l.dexpiproj")
    r = inlezen.laad(p, [pad])
    assert not r["mislukt"], r
    heel(p)
    bak = sorted((i for i in p.items.values() if i["type"] == "lekbak"), key=lambda i: i["bb"][0])
    assert [i["bb"][0] for i in bak] == [0, 100, 200]
    for i in bak:
        assert len(p.aan[i["id"]]) == 1
        c = p.conns[next(iter(p.aan[i["id"]]))]
        assert {p.items[c[e]]["type"] for e in "ab"} == {"lekbak", "lekpunt"}
        assert c["medium"] == "overig"
    assert {i["bb"][0] for i in p.einden() if i["bb"][0] < 300} == {10}
    assert len(p.bij("9009", 10, 0, .5)) == 1 and p.bij("9009", 10, 0, .5)[0][1]["geom"][0][0] == 10


def test_aantal_poorten_in_dexpi(p, tmp_path):
    from lxml import etree
    D = lambda op, **q: bewerken.voer_uit(p, op, q, "jij")

    def poorten():
        r = exporteren.alles(p, tmp_path / "uit")
        assert r["goed"], r["fouten"]
        x = etree.parse(str(tmp_path / "uit" / "fabriek.dexpi.xml"))
        o = next(o for o in x.iter("Object") if o.findtext("Data[@property='PipingComponentName']/String") == "PV-900101")
        return o.find("Data[@property='NumberOfPorts']/DataReference").get("data").split(".")[-1]
    assert poorten() == "TwoPortValve"
    k = p.item("PV900101")["id"]
    D("poort_toevoegen", item=k, naam="ACT", x=50, y=2.5)  # stuursignaal is geen poort voor het proces
    assert poorten() == "TwoPortValve"
    D("wijzig", item=k, type="mixproof")
    assert poorten() == "FourPortValve"


def test_koppelen_tussen_tekeningen():
    from dexpi_engineering import herstel
    p = Project()
    n = [0]

    def vlag(s, y, naam, med="cip", x=0, **ref):
        n[0] += 1
        i, e = f"{s}:V{n[0]}", f"{s}:E{n[0]}"
        items[s] += [{"id": i, "sheet": s, "type": "verwijzing", "tag": None, "bb": [x, y, x + 10, y + 5], "opm": "", "ref": {"code": None, "tekening": None, "naam": naam, "richting": None, **ref}},
                     {"id": e, "sheet": s, "type": "eind", "tag": None, "bb": [x + 30, y, x + 30, y], "opm": ""}]
        conns[s].append({"id": f"{s}:C{n[0]}", "sheet": s, "a": i, "ap": "", "b": e, "bp": "", "medium": med, "dir": 0, "dirbron": "", "geom": [[x + 10, y], [x + 30, y]], "bron": "dxf"})
        return i
    items, conns = collections.defaultdict(list), collections.defaultdict(list)
    # verdeelschema 9011 met zes circuits, en daaronder een oude kopie zonder codes
    nieuw = [vlag("9011", 10 * k, f"9011-0{k} / Tank {k}", code="C1F" if k < 4 else f"C{k}X", tekening="9101", circuit=f"9011-0{k}", doel_tag=f"PV90{k}048") for k in range(1, 7)]
    oud = [vlag("9011", 1000 + 10 * k, f"9011-0{k} / Tank {k}", tekening="9101", circuit=f"9011-0{k}", doel_tag=f"PV90{k}048") for k in range(1, 7)]
    plus, min_ = vlag("9011", 80, "CIP+ 9011 / CIP set 9001", code="C1A", tekening="9001", circuit="CIP+ 9011"), vlag("9011", 90, "CIP- 9011 / CIP set 9001", code="C1B", tekening="9001", circuit="CIP- 9011")
    # op de set hebben aanvoer en retour per ongeluk dezelfde code
    set_min, set_plus = vlag("9001", 0, "CIP-9011 / CIP-verdeelschema", code="C1A", tekening="9011"), vlag("9001", 10, "CIP+ 9011 / CIP-verdeelschema", code="C1A")
    deel = vlag("9101", 0, "CIP+ 9011-01/-03 / CIP-verdeelschema", code="C1F", tekening="9011")
    rest = [vlag("9101", 10 * k, f"CIP+ 9011-0{k}", code=f"C{k}X", tekening="9011") for k in range(4, 7)]
    weg = vlag("9101", 200, "Stoom", med="stoom", tekening="9300")
    for s in items:
        p.laad_sheet({"id": s, "titel": "Proef", "rev": 1, "bestand": s, "extent": [0, 0, 1, 1]}, items[s], [], conns[s], [], b"{}")
    herstel.koppel_tekeningen(p)
    paren = {frozenset((c["a"], c["b"])) for c in p.conns.values() if not c["geom"]}
    assert paren == {frozenset(q) for q in [(plus, set_plus), (min_, set_min), *((v, deel) for v in nieuw[:3]), *zip(nieuw[3:], rest)]}
    st = werklijst.vlaggen(p)
    assert {st[i]["status"] for i in oud} == {"kopie"} and st[weg]["status"] == "ontbreekt" and st[deel]["status"] == "gekoppeld"
    # nog een keer koppelen verandert niets
    assert herstel.koppel_tekeningen(p) == 0
