"""Generate a standalone offline editor; the Python validator remains authoritative."""
import json
from pathlib import Path
from .corrections import projection


def render_editor(context, ledger, geometry=None, session=None, cad=None):
    data = projection(context)
    data["cad"] = cad
    imported = context.get("supplied_context",{}).get("dxf_import",{})
    data["owners"] = {handle:o["id"] for o in imported.get("objects",[])
                      if o["id"] in context["model"]["items"]
                      for handle in o.get("source_handles",[o["handle"]])}
    data["geometry"] = geometry or []
    if session is not None:
        data["session"] = session
    data["items"] = context["model"]["items"]
    data["instruments"] = context["model"]["instruments"]
    data["findings"] = ledger["findings"]
    data["summary"] = ledger["summary"]
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("&","\\u0026").replace("<","\\u003c").replace(">","\\u003e")
    template = Path(__file__).with_name("editor.html").read_text(encoding="utf-8")
    script = Path(__file__).with_name("editor.js").read_text(encoding="utf-8")
    return template.replace("__SCRIPT__",script).replace("__DATA__",payload)

def write_editor(path, context, ledger, geometry=None, cad=None):
    page = render_editor(context, ledger, geometry, cad=cad)
    with Path(path).open("x", encoding="utf-8") as file:
        file.write(page)
