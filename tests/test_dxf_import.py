"""Fictional folder import, draft connector proposals and lossless failure reporting."""
import json
from pathlib import Path
import tempfile
import unittest
import ezdxf

from dexpi_engineering.dxf_import import import_folder, drawings
from dexpi_engineering.import_wizard import TEMPLATE
from dexpi_engineering import project
from dexpi_engineering.corrections import digest, projection, FORMAT
from dexpi_engineering.project_editor import render, make_server


def make_drawing(path, number, before=None, after=None):
    doc=ezdxf.new()
    doc.layers.new("PROCESS")
    m=doc.modelspace()
    for block in ("VALVE","OPC_IN","OPC_OUT"):
        b=doc.blocks.new(block)
        b.add_line((-1,0),(1,0))
    def insert(block, xy, attrs):
        ref=m.add_blockref(block,xy)
        for k,v in attrs.items():ref.add_attrib(k,v,insert=xy)
    insert("VALVE",(15,0),{"TAG":f"YV{number:04d}"})
    if before:
        insert("OPC_IN",(0,0),{"CODE":before[0],"DRAWING":before[1]})
    if after:
        insert("OPC_OUT",(30,0),{"CODE":after[0],"DRAWING":after[1]})
    # Deliberately reverse one pipe; connector orientation is structural only.
    m.add_line((11,0),(0,0),dxfattribs={"layer":"PROCESS"})
    m.add_line((30,0),(19,0),dxfattribs={"layer":"PROCESS"})
    doc.saveas(path)


class FolderImportTests(unittest.TestCase):
    def test_large_tank_and_valve_media(self):
        from dexpi_engineering.extract import extract
        from dexpi_engineering.dxf_import import to_context
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"drawing.dxf"
            doc = ezdxf.new()
            doc.blocks.new("VESSEL").add_circle((0,0),100)
            doc.blocks.new("V").add_circle((0,0),1)
            m = doc.modelspace()
            m.add_blockref("VESSEL",(0,0))
            m.add_blockref("V",(110,0))
            m.add_line((100,0),(109,0),dxfattribs={"layer":"P"})
            m.add_line((111,0),(120,0),dxfattribs={"layer":"W"})
            doc.saveas(path)
            blocks = {"VESSEL":{"class":"Tank","ports":{"out":[100,0]}},
                      "V":{"class":"OperatedValve","ports":{"A":[-1,0],"B":[1,0]},
                           "port_media":{"A":"product","B":"water"},"states":{"open":[["A","B"]],"closed":[]}}}
            rules = Path(tmp)/"rules.json"
            rules.write_text(json.dumps(dict(TEMPLATE,blocks=blocks,pipe_layers={"P":"product","W":"water"})))
            draft = extract(path,rules)
            ctx = to_context(draft,"Sheet")
            tank,valve = draft["objects"]
            self.assertEqual(ctx["model"]["items"][tank["id"]]["kind"],"tank")
            self.assertEqual(len(draft["links"]),3)
            ports = ctx["port_state_model"]["items"][valve["id"]]["poorten"]
            self.assertEqual([p["medium"] for p in ports],["product","water"])

            from dexpi_engineering.routes import find_route
            draft_project = project.create("Mixed",[ctx])
            start = {"sheet":"Sheet","item":tank["id"],"port":"out"}
            end = {"sheet":"Sheet","item":valve["id"],"port":"B"}
            with self.assertRaises(ValueError):
                find_route(draft_project,start,end,"product")
            for state in ("closed","open"):
                observed = {("Sheet",valve["id"]):{"conditional":False,"state":state,"active":state=="open"}}
                route = find_route(draft_project,start,end,"product",end_medium="water",observed_states=observed)
                self.assertEqual(route["found"],state=="open")

    def test_preview_before_recognition(self):
        from dexpi_engineering.import_wizard import preview_drawing
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"drawing.dxf"
            make_drawing(path,1)
            doc = ezdxf.readfile(path)
            doc.modelspace().add_text("Preview label")
            doc.saveas(path)
            target = path.with_suffix(".html")
            preview_drawing(path, dict(TEMPLATE, blocks={}, pipe_layers={}), target)
            page = target.read_text(encoding="utf-8")
            self.assertIn("VALVE", page)
            self.assertIn("Preview label", page)

    def test_rotated_compound_valve(self):
        from dexpi_engineering.extract import extract
        from dexpi_engineering.dxf_import import to_context
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"drawing.dxf"
            doc = ezdxf.new()
            for name in ("BODY", "HEAD"):
                doc.blocks.new(name).add_line((0,0),(1,0))
            m = doc.modelspace()
            body = m.add_blockref("BODY",(10,20),dxfattribs={"rotation":90})
            head = m.add_blockref("HEAD",(10,23))
            doc.saveas(path)
            states = {"open":[["A","B"]],"closed":[]}
            rule = {"class":"OperatedValve","ports":{"A":[-1,0],"B":[1,0]},
                    "parts":[{"block":"HEAD","offset":[3,0]}],"states":states}
            rules = Path(tmp)/"rules.json"
            rules.write_text(json.dumps(dict(TEMPLATE,blocks={"BODY":rule})))
            draft = extract(path,rules)
            valve, = draft["objects"]
            self.assertEqual(valve["source_handles"],[body.dxf.handle,head.dxf.handle])
            model = to_context(draft,"Sheet")["port_state_model"]
            self.assertEqual(model["items"][valve["id"]]["standen"],states)

    def test_42_drawings_partial_failure_and_cross_sheet_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"input";source.mkdir()
            rules=root/"rules.json";rules.write_text(json.dumps(TEMPLATE),encoding="utf-8")
            for n in range(42):
                make_drawing(source/f"S{n:02d}.DXF",n,
                    (f"LINE-{n-1}",f"S{n-1:02d}") if n else None,
                    (f"LINE-{n}",f"S{n+1:02d}") if n<41 else None)
            (source/"broken.dxf").write_text("not a DXF")
            (source/"ignore.txt").write_text("ignore")
            original={p.name:p.read_bytes() for p in drawings(source)}
            events=[]
            result=import_folder(source,rules,root/"out","Fictional 42",lambda i,n,row:events.append((i,n,row["status"])))
            self.assertEqual((result["total"],result["imported"],result["failed"]),(43,42,1))
            self.assertEqual(result["status"],"partial")
            self.assertEqual(len(events),86)
            p=project.read(root/"out"/"project.json")
            self.assertEqual(len(p["sheets"]),42)
            from dexpi_engineering.project_editor import projection as project_view
            self.assertTrue(project_view(p)["sheets"][0]["cad"]["labels"])
            self.assertEqual(p["links"],[])
            matches=project.candidates(p)
            self.assertEqual(len(matches),41)
            self.assertTrue(all(not c["ambiguous"] for c in matches))
            self.assertEqual(project.validate(p)["physical_edges"],84)
            match=matches[0]
            revised=project.apply_links(p,{"format":project.PATCH_FORMAT,"schema_version":1,
                 "base_sha256":digest(p),"actions":[{"kind":"connect","id":"L1","out":match["out"],"in":match["in"],"note":"fictional review"}]})
            self.assertEqual(len(revised["links"]),1)
            self.assertEqual(p["links"],[])
            self.assertEqual(len(projection(p["sheets"]["S00"]["context"])["opens"]),1)
            self.assertIn("drawing-filter",render(p))
            self.assertEqual(original,{p.name:p.read_bytes() for p in drawings(source)})
            self.assertEqual(len(list((root/"out"/"drawings").glob("*/connection-review.html"))),42)
            self.assertTrue((root/"out"/"import-report.json").exists())
            with self.assertRaises(FileExistsError):import_folder(source,rules,root/"out","Fictional 42")
    def test_imported_sheet_review_saves_fresh_project(self):
        from threading import Thread
        from http.client import HTTPConnection
        import re
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"input";source.mkdir()
            make_drawing(source/"A.dxf",1)
            rules=root/"rules.json";rules.write_text(json.dumps(TEMPLATE))
            import_folder(source,rules,root/"out","Fictional")
            model=project.read(root/"out"/"project.json")
            context=model["sheets"]["A"]["context"]
            view=projection(context)
            proposal={k:view[k] for k in ("format","schema_version","sheet","source_id","base_sha256")}
            proposal.update(status="proposed",actions=[{"id":"a","kind":"intentional","source":view["opens"][0]["id"],"note":"fictional verified open end"}])
            with make_server(model,None,root/"review",0) as server:
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                client=HTTPConnection("127.0.0.1",server.server_port,timeout=20)
                try:
                    client.request("GET","/")
                    page=client.getresponse().read().decode()
                    token=json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',page).group(1))["session"]["token"]
                    client.request("GET","/sheet-review?sheet=A")
                    res=client.getresponse();self.assertEqual(res.status,200);self.assertIn(b"DEXPI Engineering",res.read())
                    client.request("POST","/apply-sheet-review",json.dumps(proposal),{"Content-Type":"application/json","X-Review-Token":token})
                    res=client.getresponse();body=json.loads(res.read())
                    self.assertEqual(res.status,200,body)
                    revised=project.read(root/"review"/"project-revision-2.json")
                    self.assertEqual(revised["revision"],2)
                    self.assertTrue(projection(revised["sheets"]["A"]["context"])["opens"][0]["intentional"])
                    self.assertEqual(model,project.read(root/"out"/"project.json"))
                finally:
                    client.close();server.shutdown();thread.join(timeout=10)

    def test_excluded_layers_are_absent_from_cad_and_recognition(self):
        from dexpi_engineering.extract import extract
        from dexpi_engineering.cad_view import cad_view
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"drawing.dxf"
            make_drawing(path,1)
            doc = ezdxf.readfile(path)
            doc.layers.new("Notes")
            doc.blocks.get("VALVE").add_circle((0,0),1)
            doc.modelspace().add_text("Comment",dxfattribs={"layer":"Notes"})
            doc.modelspace().query("INSERT")[0].attribs[0].dxf.layer="Notes"
            doc.saveas(path)
            ignored = ["notes","process"]
            rules = Path(tmp)/"rules.json"
            rules.write_text(json.dumps(dict(TEMPLATE,ignore_layers=ignored)))
            draft = extract(path,rules)
            self.assertFalse(draft["pipes"])
            self.assertFalse(draft["text_candidates"])
            self.assertIsNone(draft["objects"][0]["tag"])
            view = cad_view(path,ignored)
            self.assertEqual(list(view["labels"].values()),[["INSERT","VALVE"]])

    def test_empty_recognition_is_not_reported_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"input";source.mkdir()
            ezdxf.new().saveas(source/"empty.dxf")
            rules=root/"rules.json";rules.write_text(json.dumps(TEMPLATE))
            r=import_folder(source,rules,root/"out","Empty")
            self.assertEqual(r["status"],"failed")
            self.assertFalse((root/"out"/"project.json").exists())
