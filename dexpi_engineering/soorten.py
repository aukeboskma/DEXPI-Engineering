"""Soorten onderdelen: herkenning van CAD-blokken, poorten en standen.

Eén tabel voor alles: naam in de app, DEXPI-soort en hoeveel poorten er horen te zijn.
"""
from __future__ import annotations

import collections
import re

# sleutel: (categorie, dexpi-soort, naam in de app, vaste poorten of None)
TYPES: dict[str, tuple[str, str, str, tuple[str, ...] | None]] = {
    "mixproof": ("klep", "on_off_valve", "Dubbelzittingsklep / mixproof (4 poorten)", ("B-L", "B-R", "O-L", "O-R")),
    "zitting": ("klep", "on_off_valve", "Enkelzittingsklep (2 poorten)", None),
    "omschakel": ("klep", "on_off_valve", "Omschakelklep (3 of meer poorten)", None),
    "vlinder": ("klep", "butterfly_valve", "Vlinderklep", None),
    "afsluiter": ("klep", "manual_valve", "Handafsluiter", None),
    "afsluiter_auto": ("klep", "on_off_valve", "Afsluiter met aandrijving", None),
    "regelklep": ("klep", "control_valve", "Regelklep", None),
    "terugslag": ("klep", "check_valve", "Terugslagklep", None),
    "veiligheid": ("klep", "relief_valve", "Veiligheids-/vacuümklep", None),
    "magneet": ("klep", "solenoid_valve", "Magneetventiel", None),
    "naald": ("klep", "needle_valve", "Naald-/regelafsluiter", None),
    "drukregelaar": ("klep", "pressure_regulator", "Drukregelaar", None),
    "monster": ("klep", "sample_point", "Monsterkraan", None),
    "tank": ("apparaat", "tank", "Tank", None),
    "vat": ("apparaat", "vessel", "Vat", None),
    "pomp": ("apparaat", "centrifugal_pump", "Pomp", None),
    "wisselaar": ("apparaat", "heat_exchanger", "Warmtewisselaar", None),
    "verwarmer": ("apparaat", "heater", "Verwarmer", None),
    "centrifuge": ("apparaat", "centrifuge", "Separator / bactofuge", None),
    "roerwerk": ("apparaat", "agitator", "Roerwerk", None),
    "tankwagen": ("apparaat", "truck", "Tankwagen", None),
    "membraan": ("apparaat", "membrane", "Membraansectie (RO / UF)", None),
    "demper": ("apparaat", "pulsation_damper", "Pulsatiedemper", None),
    "lekbak": ("apparaat", "sump", "Lekbak", None),
    "apparaat": ("apparaat", "other", "Apparaat (overig)", None),
    "filter": ("hulpstuk", "strainer", "Filter", None),
    "condenspot": ("hulpstuk", "steam_trap", "Condenspot", None),
    "slang": ("hulpstuk", "flexible_hose", "Slang / compensator", None),
    "meethuis": ("hulpstuk", "other", "Instrumenthuis (Varivent)", None),
    "sproeier": ("hulpstuk", "other", "Sproeibol (reiniging)", None),
    "monsterpunt": ("hulpstuk", "sample_point", "Monsterpunt", None),
    "ontluchting": ("hulpstuk", "relief_valve", "Ontluchting", None),
    "hulpstuk": ("hulpstuk", "other", "Hulpstuk (overig)", None),
    "afvoer": ("hulpstuk", "drain", "Afvoer", None),
    "onbekend": ("hulpstuk", "other", "Onbekend blok", None),
}
# niet door de gebruiker te kiezen: verbindingspunten en verwijzingen
INTERN = {"knoop": "T-stuk / knooppunt", "eind": "Open einde", "grens": "Einde van de leiding",
          "verwijzing": "Verwijzing naar andere tekening", "lekpunt": "Verwijzing op tekening", "instrument": "Instrument"}


def naam(t: str) -> str:
    return TYPES[t][2] if t in TYPES else INTERN.get(t, t)


def vak(it: dict) -> list[float]:
    """omtrek van het hele onderdeel: klephuis met bolle kop"""
    b, k = it["bb"], it.get("kop")
    return [min(b[0], k[0]), min(b[1], k[1]), max(b[2], k[2]), max(b[3], k[3])] if k else list(b)


def poortnaam(type_: str, zijde: str, medium: str | None) -> str:
    """naam die zegt waar de poort voor is, als dat duidelijk is; anders de zijde (L, R, B of O)"""
    if type_ in ("tank", "vat") and zijde == "B" and medium == "cip":
        return "CIP"
    if type_ == "monster":
        if medium in ("cip", "lucht"):
            return medium.upper()
        return "UIT" if zijde == "O" else "P"
    return zijde


SENSOR_LETTER = {"L": "niveau", "T": "temperatuur", "P": "druk", "F": "stroming", "Q": "kwaliteit", "C": "geleidbaarheid", "S": "toerental", "B": "stand", "Z": "stand", "G": "stand", "D": "dichtheid", "A": "analyse"}


def sensornaam(tag: str | None, functies=None) -> str:
    """LSHH128105 -> 'Niveauschakelaar hoog-hoog'"""
    f = voorvoegsel(tag or "") or next((x for x in functies or [] if x), "")
    if not f:
        return "Sensor"
    if f == "SC":
        return "Toerenregeling"
    if f == "BS":
        return "Standmelder"
    if f == "BZ":
        return "Standbeveiliging"
    if f == "MN":
        return "Monstername"
    k = f.lstrip("md")
    wat = {"m": "massastroom", "M": "massastroom", "d": "drukverschil"}.get(f[0]) or SENSOR_LETTER.get(k[:1], "")
    if not wat:
        return f"Sensor {f}"
    r = f[2:] if f[0] in "mMd" else f[1:]
    soort = "schakelaar" if r.startswith("S") else "meting"
    return f"{wat}{soort}".capitalize() + {"HH": " hoog-hoog", "H": " hoog", "LL": " laag-laag", "L": " laag", "M": " midden"}.get(r[1:] if soort == "schakelaar" else "", "")


def cat(t: str) -> str:
    return TYPES[t][0] if t in TYPES else t


MEDIA = {"product": "Product", "cip": "CIP", "water": "Water", "ijswater": "IJswater", "heetwater": "Heet water",
         "accuwater": "Accuwater", "stoom": "Stoom / condensaat", "lucht": "Perslucht", "signaal": "Stuursignaal", "overig": "Overig"}
LAAG_MEDIUM = {
    "CP_Process": "product", "CP_Process_derder": "product", "CP_CIP": "cip", "04-CIP VEILIG": "cip", "CP_CIP_Hide": "cip",
    "CP_Service": "accuwater", "Water": "water", "04-WATER": "water", "CP_service hot": "heetwater", "CP_Service_COLD": "ijswater",
    "Stoom": "stoom", "CP_Air": "lucht", "CP_Electric": "signaal", "CP_Process_40bar": "product", "CP_Process Hide": "product",
    "CP_Process_hide": "product", "CP_Polished water": "water", "04-LUCHT": "lucht", "CP_Process water thin": "water",
    "REINIGING": "cip", "NASPOEL": "water",
}
TAGLAGEN = {"CP_Item", "PJG_GEN - Equipement texte"}


def is_taglaag(laag: str) -> bool:
    """vaste taglagen, en lagen van leveranciers die op 'tagnaam' of 'tagname' eindigen"""
    return laag in TAGLAGEN or bool(re.search(r"tagna(am|me)$", laag, re.I))


BLOK: dict[str, str] = {}


def _b(type_: str, *namen: str) -> None:
    for n in namen:
        BLOK[n] = type_


_b("decor", *("Isolatie Isolatie-5 Afschot Rev RevisionSymbRight RevisionSymbLeft F00001 F00003 F00007 FO0001 FO0003 FO0007 FO0029 "
              "Fo0029 FO0004 FG0002 FG0004 FG0005 FG0007 FG0060 DRWRED FK0115 FK0040 FK0013 VALACTM A$C6BF34835 Capacity_block "
              "TANK_MANHOLE_LKDC430_11646336993600 EXPANS SFLOMOT TPPCHEAD TPPC_A1 flow_CIP KEERROL Slang FG0006 Inhoud_block ITEM "
              "Q230 Muur FG0016 FG0057 DRWARR Medium_block Eindkap A$C164D4FA2 INSGEN1 VALACTP SD GENCAA").split(),
   "ISO ASSUMED NOZZLE", "VAT PID", "flow CIP", "ISO Inlet-Outlet Flow Arrow",
   "3. Seal water on pump")
_b("demper", "PD")
_b("sproeier", "SPROEIER GEHEEL", "SPROEIER HALF")
_b("mixproof", "FK0008")
_b("zitting", "FK0039", "FK0076")
_b("vlinder", "FK0123", "FK0017", "FK0018", "Fk0121", "FK0019", "VALBUTHC")
_b("afsluiter", "FK0031", "FK0012", "VALGENH")
_b("afsluiter_auto", "FK0033", "FK0071", "VALGEN2A")
_b("terugslag", "FK0042", "FK0043", "Fk0118")
_b("naald", "FK0048")
_b("veiligheid", "FK0054", "FK0111", "FK0110", "VALSPR", "VV")
_b("drukregelaar", "FK0109")
_b("regelklep", "FK0063", "FK0032", "Fk0032", "FK0106", "VALREGS", "Fk0120")
_b("magneet", "Fk0034")
_b("monster", "FK0072", "FK0113", "sampling valve auto")
_b("filter", "FE0006", "sterielfilter", "Filter")
_b("condenspot", "FE0009", "GENSTM")
_b("monsterpunt", "Septum", "MN", "sampling", "Microport")
_b("slang", "FE0005", "compensator")
_b("meethuis", "Varivent", "HALVE VARIVENT")
_b("ontluchting", "Ontluchting")
_b("hulpstuk", "LG0033", "SYPHONPIJP", "FE0007", "FE0027", "FE0004", "FE0132", "InlineConnection Dubbel", "Beluchting")
_b("afvoer", "FE0133", "FE0085", "Drain", "GENFUN", "GOOT RMO SLANG", "HoseTrough", "Drain-5", "D-BTD")
_b("pomp", "FH0003", "FH0005", "FH0008", "PUMCEN", "Tapflo", "pneum pomp")
_b("tank", "FJ0128", "FJ0026", "FJ0136", "FJ0140", "FJ0200", "FAA042", "FJ0107", "FJ0095")
_b("wisselaar", "FF0005", "FF0008", "FF0009", "FF0013", "FF0006")
_b("verwarmer", "FF0021", "HE", "he12", "Electrical heater")
_b("vat", "OST", "Interseptor", "Interseptor 2", "BTD", "Expijp")
_b("apparaat", "HC", "hc", "FA0020", "DIN 13-30 - Compressor - general")
_b("lekbak", "drip tray", "Lekdetectie bak")
_b("tankwagen", "FO0024")
_b("roerwerk", "A$C6BF34835", "GENAGI")
_b("centrifuge", "bactu1", "bactofug")
_b("lekpunt", "OnPage Connector")
_b("verwijzing", "FO0036", "FO0037")
_b("zitting", *("phi_12567047610 phi_12567095580 phi_12567096040 phi_12567096730 phi_12567097520 phi_12567112060 phi_12568076910 "
                "phi_12569791010 phi_12892269090").split())
_b("veiligheid", "phi_12569715730", "phi_12569791610", "phi_12574034910")
_b("centrifuge", "phi_12569688190")
_b("pomp", "phi_12567271950")
_b("tank", "phi_12567274710")
_b("filter", "phi_12568160340")
# blokken met een beweeglijke zitting: de lijnen in het symbool laten de ruststand zien
ZITTINGBLOK = {"FK0039", "FK0076"}
# bolle kop boven een klep: hoort bij het klephuis eronder
AANDRIJVING = {"FK0115", "VALACTM", "VALACTP", "FK0040", "FK0013"}
FLENS = {"FG0006", "FG0007"}  # aansluitstukje tussen monsternamepunt en tank of leiding
PIJLEN = {"F00001", "FO0001", "FO0029", "Fo0029"}


def kort(blok: str) -> str:
    """Naam zonder xref-voorvoegsel."""
    return blok.split("$0$")[-1]


def herken(blok: str, attrs: dict[str, str], eigen: dict[str, str] | None = None) -> str:
    """CAD-blok -> soort. 'decor' telt niet mee; 'onbekend' alleen als er een leiding op aansluit."""
    n = kort(blok)
    if eigen and n in eigen:
        return eigen[n]
    if n in BLOK:
        return BLOK[n]
    if re.fullmatch(r"TA\d{6}", n) or re.search(r"tank(?!wagen)", n, re.I):  # blok genoemd naar de tank zelf
        return "tank"
    if n.startswith("Handmatige") or "Pijl invullen" in n or n.startswith("flowpijl"):
        return "verwijzing"
    if any("ConnectorNumber" in k for k in attrs):
        return "verwijzing"
    if n.lower().endswith("tag_block"):
        return "decor"
    if n.startswith("Instr"):
        return "instrument"
    if n.startswith("phi_"):
        return "instrument" if "PID_CODE" in attrs else "decor"
    if n.startswith(("*", "Rev")):
        return "decor"
    pre = n[:2].upper()
    return {"FK": "zitting", "FE": "hulpstuk", "FJ": "tank", "FH": "pomp", "FF": "wisselaar"}.get(pre, "onbekend")


# ---------------------------------------------------------------- tags
HULPPOORT = {"LEK", "LEK2", "ACT", "LUCHT"}  # geen proceskant
TAG = re.compile(r"m?[A-Z]{1,5}\d{6}[A-Z]?|CF\d{4}")
TAG_LOS = re.compile(r"m?[A-Z]{1,5}\d{5,8}[A-Z]?")
INSTR_TAGS = set("MFT LC TE TT PT PI LT FS FT BS BZ LSHH LSLL LSH LSL mFT SC QT AT CT DT LS TS PS FI TI LI QE FE TSH PSH PSL GS ZS".split())
APP_TAGS = {"TA": ("tank", "vat", "lekbak"), "WW": ("wisselaar", "verwarmer", "apparaat"), "PU": ("pomp",), "RW": ("roerwerk",),
            "CF": ("centrifuge",), "BF": ("centrifuge",), "EH": ("verwarmer",), "PD": ("demper",), "WB": ("vat",), "LP": ("tankwagen",),
            "CE": (), "SE": (), "HE": ("wisselaar", "verwarmer")}


def voorvoegsel(tag: str) -> str:
    m = re.match(r"m?[A-Z]+", tag or "")
    return m.group(0) if m else ""


# ---------------------------------------------------------------- standen
OPEN_DICHT = {"vlinder", "afsluiter", "afsluiter_auto", "magneet", "naald"}


def kanalen(poorten: list[dict]) -> list[list[str]] | None:
    """Platenwarmtewisselaar: poorten boven en onder horen van links naar rechts per twee bij één sectie."""
    boven = sorted((p for p in poorten if p["naam"].startswith("B")), key=lambda p: p["x"])
    onder = sorted((p for p in poorten if p["naam"].startswith("O")), key=lambda p: p["x"])
    if len(boven) + len(onder) != len(poorten) or len(boven) % 2 or len(onder) % 2:
        return None
    return [[r[i]["naam"], r[i + 1]["naam"]] for r in (boven, onder) for i in range(0, len(r), 2)]


def standen(type_: str, poorten: list[dict], doorgang: list[list[str]] | None = None, blok: str = "") -> dict[str, list[list[str]]]:
    """Welke poorten zijn in welke stand met elkaar verbonden."""
    proc = sorted(p["naam"] for p in poorten if p["naam"] not in HULPPOORT and p.get("medium") != "signaal")
    alle = [proc] if len(proc) > 1 else []
    lek = sorted(p["naam"] for p in poorten if p["naam"].startswith("LEK"))
    if cat(type_) not in ("klep", "apparaat", "hulpstuk"):
        return {}
    if type_ == "mixproof":
        kamers = collections.defaultdict(list)
        for n in proc:
            kamers[n.split("-")[0]].append(n)
        rust = [g for g in kamers.values() if len(g) > 1]
        st = {"dicht (beide leidingen apart)": rust, "open (alles verbonden)": alle}
        if lek:
            for k, g in kamers.items():
                st[f"lichten {k}"] = [g + lek]
        return st
    if type_ in ("zitting", "omschakel"):
        if len(proc) <= 2:
            return {"dicht": [], "open": alle}
        return {"rust": [g for g in (doorgang or []) if len(g) > 1], "bekrachtigd": alle}
    if type_ in OPEN_DICHT:
        return {"dicht": [], "open": alle}
    if type_ == "terugslag":
        return {"doorlaat (1 richting)": alle}
    if type_ in ("regelklep", "drukregelaar"):
        return {"dicht": [], "regelend": alle}
    if type_ in ("veiligheid",):
        return {"dicht": [], "afblazen": alle}
    if type_ == "monster":
        uit = [n for n in proc if n.startswith("UIT")]
        if not uit:
            return {"dicht": [], "monster nemen": alle}
        return {"dicht": [], "monster nemen": [[n, *uit] for n in proc if n.startswith("P")][:1], "reinigen": [[n, *uit] for n in proc if n.startswith("CIP")][:1]}
    if type_ in ("afvoer", "tank", "vat", "lekbak"):
        return {"altijd": alle}
    if type_ == "tankwagen":
        return {"los": [], "aangekoppeld": alle}
    if type_ == "wisselaar":
        k = kanalen([p for p in poorten if p["naam"] in proc])
        if k:
            return {"altijd": k}
    if type_ in ("wisselaar", "verwarmer", "pomp", "centrifuge"):
        per = collections.defaultdict(list)
        for p in poorten:
            if p["naam"] in proc:
                per[p.get("medium")].append(p["naam"])
        return {"altijd": [sorted(g) for g in per.values() if len(g) > 1]}
    return {"altijd": alle}
