"""Offline and loopback-only browser review of multi-sheet drafts."""
import json
import base64
import binascii
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import time
from . import eventlog
from .http_request import read_body, discard_body
from .corrections import digest
from .route_checks import run_checks

from .project import validate, candidates, sheet_index, apply_links, add_sheet, write, PATCH_FORMAT
from .activation import empty_matrix, validate_matrix
from .routes import find_route


def projection(project, matrix=None):
    report=validate(project)
    index=sheet_index(project)
    if matrix is None:
        matrix=empty_matrix(project)
    validate_matrix(project,matrix)
    sheets=[]
    for s,r in project["sheets"].items():
        c=r["context"]
        model,shell=c["model"],c["port_state_model"]
        items=[]
        for i,obj in model["items"].items():
            spec=shell["items"][i]
            items.append({"id":i,"tag":obj.get("tag"),"kind":obj.get("kind"),"category":obj["cat"],
                          "bb":obj.get("bb"),"ports":[{"port":p["naam"],"medium":p["medium"],"xy":p.get("xy")} for p in spec["poorten"]],
                          "states":list(spec.get("standen") or {})})
        imported=c.get("supplied_context",{}).get("dxf_import",{})
        sheets.append({"id":s,"cad":imported.get("cad"),"rules":imported.get("rules"),"items":items,"import_findings":imported.get("findings",[]),"edges":[{"id":e["id"],"medium":e["svc"],"points":e.get("geom",[]),
                       "from":e["from"],"to":e["to"]} for e in index[s]["edges"].values()]})
    return {"report":report,"sheets":sheets,"links":project["links"],"candidates":candidates(project),
            "matrix":matrix,"patch_format":PATCH_FORMAT}


def render(project, matrix=None, session=None):
    data=projection(project,matrix)
    if session:
        data["session"]=session
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False).replace("&","\\u0026").replace("<","\\u003c").replace(">","\\u003e")
    here=Path(__file__).parent
    return (here/"project_editor.html").read_text(encoding="utf-8").replace("__SCRIPT__",(here/"project_editor.js").read_text(encoding="utf-8")).replace("__DATA__",payload)


def write_editor(path, project, matrix=None):
    page=render(project,matrix)
    with Path(path).open("x",encoding="utf-8") as f:
        f.write(page)


def make_server(project,matrix,out,port=8766):
    out=Path(out)
    if out.exists():
        raise ValueError("Choose a fresh output directory")
    token=secrets.token_urlsafe(32)
    page=render(project,matrix,{"token":token}).encode()
    created=False

    def save(name,data):
        nonlocal created
        if not created:
            out.mkdir(parents=True,exist_ok=False)
            created=True
        write(out/name,data)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def reply(self,status,data,content_type="application/json"):
            if not isinstance(data,bytes):
                data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers();self.wfile.write(data)
        def host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
        def do_GET(self):
            if not self.host():
                self.reply(403,{"error":"Invalid host"});return
            from urllib.parse import urlsplit, parse_qs
            location=urlsplit(self.path)
            if location.path=="/sheet-review":
                sheet=parse_qs(location.query).get("sheet",[""])[0]
                if sheet not in project["sheets"]:
                    self.reply(404,{"error":"Unknown drawing"});return
                from .connection_editor import render_editor
                c=project["sheets"][sheet]["context"]
                imported=c.get("supplied_context",{}).get("dxf_import",{})
                ledger={"findings":imported.get("findings",[]),"summary":{"mapped_partial":sum(
                    any(e[k]["item"].startswith("OPEN:") for k in ("from","to")) for e in c["model"]["conns"])}}
                self.reply(200,render_editor(c,ledger,cad=imported.get("cad")).encode("utf-8"),"text/html; charset=utf-8");return
            if self.path!="/":
                self.reply(404,{"error":"Not found"});return
            self.reply(200,page,"text/html; charset=utf-8")
        def do_POST(self):
            if not self.host() or not secrets.compare_digest(self.headers.get("X-Review-Token",""),token):
                discard_body(self, 4*1024*1024)
                eventlog.emit("local_request_refused","WARNING",status_code=403)
                self.reply(403,{"error":"Invalid session"});return
            action={p:p[1:] for p in ("/validate-links","/apply-links","/apply-sheet-review","/validate-matrix","/save-matrix","/route","/route-checks","/logs","/workbook-import","/workbook-export","/isolation-checks","/feedback-compare","/replay")}.get(self.path,"unknown")
            started=time.perf_counter()
            try:
                body=read_body(self, 4*1024*1024)
                if self.headers.get_content_type()!="application/json":
                    raise ValueError("Invalid JSON request")
                data=json.loads(body)
                if self.path in ("/validate-links","/apply-links"):
                    if not data.get("actions"):
                        raise ValueError("At least one link action is required")
                    revised=apply_links(project,data)
                    result=validate(revised)
                    if self.path=="/apply-links":
                        save(f"project-revision-{revised['revision']}.json",revised)
                        eventlog.audit("project_revision_saved",action=action,base_sha256=digest(project),result_sha256=digest(revised),revision=revised["revision"],output_written=True)
                elif self.path=="/apply-sheet-review":
                    from .corrections import apply, validate_and_export
                    sheet=data["sheet"]
                    context=project["sheets"][sheet]["context"]
                    if not data.get("actions"):
                        raise ValueError("At least one sheet correction is required")
                    revised_context,_=apply(context,data)
                    revised=add_sheet(project,revised_context,replace=True)
                    validate_and_export(context,data)
                    save(f"project-revision-{revised['revision']}.json",revised)
                    result=validate(revised)
                    eventlog.audit("project_sheet_review_saved",action=action,base_sha256=digest(project),result_sha256=digest(revised),revision=revised["revision"],output_written=True)
                elif self.path in ("/validate-matrix","/save-matrix"):
                    result=validate_matrix(project,data)
                    if self.path=="/save-matrix":
                        save(f"matrix-revision-{project['revision']}.json",data)
                        eventlog.audit("matrix_saved",action=action,base_sha256=digest(project),result_sha256=digest(data),revision=project["revision"],output_written=True)
                elif self.path=="/route":
                    result=find_route(project,data["start"],data["end"],data["medium"],data.get("matrix"),data.get("selected"),end_medium=data.get("end_medium"))
                elif self.path=="/route-checks":
                    result=run_checks(project,data)
                elif self.path=="/workbook-import":
                    from .workbook import import_workbook
                    try:
                        raw=base64.b64decode(data["workbook"],validate=True)
                    except (ValueError,binascii.Error) as exc:
                        raise ValueError("Invalid workbook encoding") from exc
                    result={"matrix":import_workbook(project,raw)}
                elif self.path=="/workbook-export":
                    from .workbook import export_workbook
                    result={"workbook":base64.b64encode(export_workbook(project,data)).decode("ascii")}
                elif self.path=="/isolation-checks":
                    from .isolation import run_isolation
                    result=run_isolation(project,data)
                elif self.path=="/feedback-compare":
                    from .feedback import compare_feedback
                    result=compare_feedback(project,data["matrix"],data["snapshot"])
                elif self.path=="/replay":
                    from .replay import parse_csv, run_replay
                    history=parse_csv(data["matrix"],data["csv"]) if "csv" in data else data["history"]
                    result=run_replay(project,data["matrix"],history,data["start"],data["end"],data["medium"])
                elif self.path=="/logs":
                    result=eventlog.read_events(data.get("kind","technical"),data.get("level"),data.get("limit",200))
                else:
                    self.reply(404,{"error":"Not found"});return
                if action!="logs":
                    counts=result.get("counts",{})
                    level="WARNING" if result.get("found") is False or counts.get("fail") or counts.get("indeterminate") or counts.get("mismatch") or any(k!="match" for k in result.get("feedback_counts",{})) else "INFO"
                    eventlog.emit("local_operation_completed",level,action=action,duration_ms=round((time.perf_counter()-started)*1000,3),found=result.get("found"),cases=result.get("cases"),status_code=200)
                self.reply(200,{"result":result})
            except Exception as exc:
                eventlog.emit("local_operation_failed","ERROR",action=action,error_type=type(exc).__name__,status_code=400,duration_ms=round((time.perf_counter()-started)*1000,3))
                self.reply(400,{"error":str(exc)})
    return HTTPServer(("127.0.0.1",port),Handler)


def serve(project,matrix,out,port=8766):
    with make_server(project,matrix,out,port) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ in a browser. Press Ctrl+C to stop.",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
