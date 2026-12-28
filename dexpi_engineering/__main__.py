"""Starten: python -m dexpi_engineering"""
from __future__ import annotations

import argparse
import logging
import multiprocessing
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(prog="dexpi-engineering", description="P&ID's (DXF) inladen, herstellen en nakijken.")
    ap.add_argument("project", nargs="?", type=Path, help="projectbestand (.dexpiproj) om te openen")
    ap.add_argument("--poort", type=int, default=8765)
    ap.add_argument("--map", type=Path, help="map met projecten")
    ap.add_argument("--geen-browser", action="store_true")
    ap.add_argument("--ai-netwerk", action="store_true", help="een AI op een andere computer mag bij /mcp, met een sleutel")
    ap.add_argument("--ai-naam", default="AI", help="naam van het model in het logboek, bijv. Qwen")
    ap.add_argument("--stdio", action="store_true", help="alleen de AI-koppeling, via stdin/stdout, op het gegeven projectbestand")
    a = ap.parse_args()
    if sys.stdout is None:  # zonder console gestart
        sys.stdout = sys.stderr = open(os.devnull, "w")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s", stream=sys.stderr)
    from .mcp_tools import maak as maak_mcp
    from .project import Fout
    from .server import App, maak
    app = App(a.map)
    if a.project:
        if not a.project.exists():
            sys.exit(f"Projectbestand niet gevonden: {a.project}")
        try:
            app.open_pad(a.project.resolve())
        except Fout as e:
            sys.exit(str(e) + (" Gebruik dan het adres van de AI-koppeling (http) in plaats van --stdio." if a.stdio else ""))
    else:
        app.open_laatste()
    mcp = maak_mcp(app, a.ai_naam)
    if a.stdio:
        if not app.p:
            sys.exit("Geef een projectbestand op.")
        return mcp.run("stdio")
    adres = f"http://127.0.0.1:{a.poort}"
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", a.poort)) == 0:
            print(f"Poort {a.poort} is al in gebruik. Draait het programma al? Kijk op {adres}, of kies een andere poort met --poort.")
            if not a.geen_browser:
                webbrowser.open(adres)
            return
    sleutel = None
    if a.ai_netwerk:
        f = app.map / "ai-sleutel.txt"
        sleutel = f.read_text().strip() if f.exists() else secrets.token_urlsafe(24)
        f.write_text(sleutel)
        print(f"AI vanaf een andere computer: http://{socket.gethostname()}:{a.poort}/mcp  met header  Authorization: Bearer {sleutel}")
    print(f"DEXPI Engineering draait op {adres}\nProjecten staan in {app.map}\nDit venster open laten; sluiten = stoppen.", flush=True)
    if not a.geen_browser:
        threading.Timer(1.2, webbrowser.open, (adres,)).start()
    import uvicorn
    uvicorn.run(maak(app, mcp, sleutel), host="0.0.0.0" if a.ai_netwerk else "127.0.0.1", port=a.poort, log_level="warning", timeout_graceful_shutdown=2)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
