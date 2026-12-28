"""Offline and loopback-only browser review of multi-sheet drafts."""
import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets

from .project import validate, candidates, sheet_index, apply_links, write, PATCH_FORMAT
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
        sheets.append({"id":s,"items":items,"edges":[{"id":e["id"],"medium":e["svc"],"points":e.get("geom",[]),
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
            if self.path!="/":
                self.reply(404,{"error":"Not found"});return
            self.reply(200,page,"text/html; charset=utf-8")
        def do_POST(self):
            if not self.host() or not secrets.compare_digest(self.headers.get("X-Review-Token",""),token):
                self.reply(403,{"error":"Invalid session"});return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=4*1024*1024 or self.headers.get_content_type()!="application/json":
                    raise ValueError("Invalid JSON request")
                data=json.loads(self.rfile.read(size))
                if self.path in ("/validate-links","/apply-links"):
                    if not data.get("actions"):
                        raise ValueError("At least one link action is required")
                    revised=apply_links(project,data)
                    result=validate(revised)
                    if self.path=="/apply-links":
                        save(f"project-revision-{revised['revision']}.json",revised)
                elif self.path in ("/validate-matrix","/save-matrix"):
                    result=validate_matrix(project,data)
                    if self.path=="/save-matrix":
                        save(f"matrix-revision-{project['revision']}.json",data)
                elif self.path=="/route":
                    result=find_route(project,data["start"],data["end"],data["medium"],data.get("matrix"),data.get("selected"))
                else:
                    self.reply(404,{"error":"Not found"});return
                self.reply(200,{"result":result})
            except Exception as exc:
                self.reply(400,{"error":str(exc)})
    return HTTPServer(("127.0.0.1",port),Handler)


def serve(project,matrix,out,port=8766):
    with make_server(project,matrix,out,port) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ in a browser. Press Ctrl+C to stop.",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
