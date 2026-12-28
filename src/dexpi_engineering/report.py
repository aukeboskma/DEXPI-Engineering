"""Self-contained, escaped HTML review. No external scripts or network."""
from html import escape


def report(result):
    e = lambda x: escape(str(x), quote=True)
    objects, pipes = result["objects"], result["pipes"]
    pts = [p for pipe in pipes for p in pipe["vertices"]]
    pts += [o["position"] for o in objects] + [p["point"] for o in objects for p in o["ports"]]
    if not pts:
        pts = [[0, 0], [1, 1]]
    x0, y0 = (min(p[i] for p in pts) for i in range(2))
    x1, y1 = (max(p[i] for p in pts) for i in range(2))
    scale = min(960 / max(x1-x0, 1), 480 / max(y1-y0, 1))
    def xy(p):
        return 40+(p[0]-x0)*scale, 40+(y1-p[1])*scale
    marks = []
    linked = {link[k] for link in result["links"] for k in ("a", "b")}
    for pipe in pipes:
        vertices = " ".join(f"{x:.2f},{y:.2f}" for x,y in map(xy, pipe["vertices"]))
        marks.append(f'<polyline points="{vertices}" stroke="#72899f" stroke-width="2.5" fill="none"><title>{e(pipe["handle"])} · {e(pipe["layer"])}</title></polyline>')
        for eid, p in zip(pipe["endpoints"], (pipe["vertices"][0], pipe["vertices"][-1])):
            x,y = xy(p)
            color = "#128064" if eid in linked else "#cf7626"
            marks.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"><title>{e(eid)}</title></circle>')
    for obj in objects:
        x,y = xy(obj["position"])
        marks.append(f'<rect x="{x-9}" y="{y-9}" width="18" height="18" rx="3" fill="#334e68"><title>{e(obj["block"])}</title></rect><text x="{x+13}" y="{y-11}">{e(obj["tag"] or "?")}</text>')
        for p in obj["ports"]:
            x,y = xy(p["point"])
            color = "#128064" if p["id"] in linked else "#cf7626"
            marks.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"><title>{e(p["id"])}</title></circle>')
    def table(headers, rows):
        return "<table><thead><tr>"+"".join(f"<th>{e(h)}</th>" for h in headers)+"</tr></thead><tbody>"+"".join(
            "<tr>"+"".join(f"<td>{e(v)}</td>" for v in row)+"</tr>" for row in rows)+"</tbody></table>"
    comparison = result.get("reference_comparison")
    comparison_html = ""
    if comparison:
        if "error" in comparison:
            comparison_html = f'<section><h2>Reference comparison refused</h2><p>{e(comparison["error"])}</p></section>'
        else:
            rows = [(r["tag_key"], ", ".join(r["dxf_classes"]), ", ".join(r["reference_classes"]), r["status"]) for r in comparison["rows"]]
            comparison_html = f'<section><h2>Reference comparison</h2><p>{e(comparison["filename"])} — tag/class only. Skipped untagged/unsupported names: {e(comparison["skipped_reference_objects"])}</p>{table(["Tag","DXF","DEXPI reference","Status"],rows)}</section>'
    stats = "".join(f'<div><strong>{e(v)}</strong><span>{e(k.replace("_"," "))}</span></div>' for k,v in result["summary"].items())
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>P&ID review — {e(result["source"]["filename"])}</title>
<style>body{{font:15px system-ui,sans-serif;color:#233649;background:#f5f7fa;margin:0}}main{{max-width:1180px;margin:auto;padding:28px}}section{{background:white;border:1px solid #dce3eb;border-radius:10px;padding:20px;margin:18px 0;overflow:auto}}h1{{margin-bottom:4px}}h2{{font-size:18px;margin-top:0}}p{{line-height:1.55}}.stats{{display:flex;flex-wrap:wrap;gap:12px}}.stats div{{background:#edf1f6;padding:14px;min-width:120px;border-radius:6px}}strong,span{{display:block}}strong{{font-size:26px}}span{{font-size:13px}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:9px;border-bottom:1px solid #e3e8ef;overflow-wrap:anywhere}}th{{background:#f1f4f8}}svg{{width:100%;background:#fbfcfe;border:1px solid #e3e8ef}}svg text{{font:12px system-ui;fill:#223b50}}.notice{{padding:12px;border-left:4px solid #cf7626;background:#fff2df}}</style>
<main><h1>P&ID extraction review</h1><p>{e(result["source"]["filename"])}</p><p class="notice"><b>DRAFT — not approved.</b> Candidate links only; no flow direction or internal equipment routes inferred. XML export, if enabled, contains inventory only.</p>
<section class="stats">{stats}</section>
<section><h2>Recognized geometry</h2><p>Blue: pipe paths / objects. Green: candidate endpoint match. Orange: unresolved or blocked endpoint. This is a schematic overlay, not the original drawing.</p><svg viewBox="0 0 1040 560" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Extracted pipeline geometry">{''.join(marks)}</svg></section>
<section><h2>Findings</h2>{table(["Severity","Code","Handles","Details"],[(f["severity"],f["code"],", ".join(f["handles"]),f["detail"]) for f in result["findings"]])}</section>
<section><h2>Objects</h2>{table(["Tag","Class","Block","Handle","Ports"],[(o["tag"] or "?",o["dexpi_class"],o["block"],o["handle"],", ".join(p["name"] for p in o["ports"])) for o in objects])}</section>
<section><h2>Candidate connections</h2>{table(["Endpoint A","Endpoint B","Gap (drawing units)"],[(l["a"],l["b"],format(l["distance"],".6g")) for l in result["links"]])}</section>
{comparison_html}
<section><h2>DEXPI export</h2><p>{e(result.get("dexpi_export", "Not requested"))}</p></section>
<section><h2>Source traceability</h2>{table(["Field","Value"],result["source"].items())}<p>Ignored entities: {e(result["ignored_entities"])}</p><p>Other unprocessed entities: {e(result["unprocessed_entities"])}</p></section></main></html>"""
