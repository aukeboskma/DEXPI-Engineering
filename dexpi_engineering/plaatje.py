"""PNG van een stukje tekening, zodat een AI met beeld kan meekijken."""
from __future__ import annotations

import io
import json

from PIL import Image, ImageDraw, ImageFont

from . import soorten as S
from .project import Fout, Project

KLEUR = {"product": "#2e7d32", "cip": "#e08a00", "accuwater": "#7b61c4", "water": "#1976d2", "heetwater": "#c62828", "ijswater": "#0097a7", "stoom": "#d81b60", "lucht": "#607d8b", "signaal": "#7cb342"}


def _font(n):
    for f in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, n)
        except OSError:
            pass
    return ImageFont.load_default(n)


def png(p: Project, sheet: str, bb=None, breed: int = 1400) -> bytes:
    if sheet not in p.sheets:
        raise Fout(f"Tekening '{sheet}' bestaat niet.")
    e = bb or p.sheets[sheet]["extent"]
    e = [float(v) for v in e]
    w, h = max(e[2] - e[0], 5), max(e[3] - e[1], 5)
    k = min(breed / w, breed / h)
    im = Image.new("RGB", (max(1, int(w * k)), max(1, int(h * k))), "white")
    d = ImageDraw.Draw(im)
    P = lambda q: ((q[0] - e[0]) * k, (q[1] - e[1]) * k)
    T = json.loads(p.tekens(sheet))
    zicht = lambda g: any(e[0] - 5 <= q[0] <= e[2] + 5 and e[1] - 5 <= q[1] <= e[3] + 5 for q in g)
    for soort, kl in (("lijn", "#c9c9c9"), ("sym", "#444444")):
        for pad in T.get("paden", {}).get(soort, "").split("M")[1:]:
            g = [tuple(map(float, q.split())) for q in pad.split("L")]
            if not zicht(g) and len(g) > 2:
                continue
            d.line([P(q) for q in g], fill=kl, width=1)
    for c in p.conns.values():
        if c["sheet"] == sheet and c["geom"]:
            d.line([P(q) for q in c["geom"]], fill=KLEUR.get(c["medium"], "#000"), width=max(2, min(5, int(k * .5))))
    for i in p.per_sheet[sheet]:  # sensor naar meetpunt
        it = p.items[i]
        if it["type"] == "instrument" and (it.get("meet") or it.get("meet_xy")):
            a = [(it["bb"][0] + it["bb"][2]) / 2, (it["bb"][1] + it["bb"][3]) / 2]
            if it.get("meet"):
                v = S.vak(p.items[it["meet"]])
                b = [min(max(a[0], v[0]), v[2]), min(max(a[1], v[1]), v[3])]
            else:
                b = it["meet_xy"]
            d.line([P(a), P(b)], fill="#8e24aa", width=2)
            d.ellipse([P(b)[0] - 3, P(b)[1] - 3, P(b)[0] + 3, P(b)[1] + 3], fill="#8e24aa")
    f = {}
    for x, y, hh, r, t in T.get("teksten", []):
        n = max(7, int(hh * k * 1.25))
        if zicht([(x, y)]) and n >= 8:
            f.setdefault(n, _font(n))
            if r % 180 == 90:
                b = Image.new("L", (int(f[n].getlength(t)) + 2, n + 4), 0)
                ImageDraw.Draw(b).text((0, 0), t, 255, f[n])
                b = b.rotate(90, expand=True)
                q = P((x, y))
                im.paste("#222", (int(q[0]) - n, int(q[1]) - b.height), b)
            else:
                d.text((P((x, y))[0], P((x, y))[1] - n), t, fill="#222", font=f[n])
    for i in p.per_sheet[sheet]:
        it = p.items[i]
        q = P(((it["bb"][0] + it["bb"][2]) / 2, (it["bb"][1] + it["bb"][3]) / 2))
        if it["type"] == "eind":
            d.ellipse([q[0] - 7, q[1] - 7, q[0] + 7, q[1] + 7], outline="red", width=3)
        elif it["type"] == "grens":
            d.rectangle([q[0] - 4, q[1] - 4, q[0] + 4, q[1] + 4], outline="#666", width=2)
        elif it["type"] == "knoop":
            d.ellipse([q[0] - 2.5, q[1] - 2.5, q[0] + 2.5, q[1] + 2.5], fill="black")
        elif it["type"] in S.TYPES:
            v = S.vak(it)
            a, b = P(v[:2]), P(v[2:])
            d.rectangle([*a, *b], outline="#2962ff", width=1)
            for r in p.poortlijst(i):
                z = P((r["x"], r["y"]))
                d.rectangle([z[0] - 2, z[1] - 2, z[0] + 2, z[1] + 2], fill="#999" if r.get("vrij") else "#2962ff")
    uit = io.BytesIO()
    im.save(uit, "PNG", optimize=True)
    return uit.getvalue()
