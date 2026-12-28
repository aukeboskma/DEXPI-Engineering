"""Fictitious cross-drawing process tests. No production data."""
import copy
import unittest

from dexpi_engineering.project import create, validate, candidates, apply_links, add_sheet, PATCH_FORMAT, endpoint
from dexpi_engineering.corrections import digest
from dexpi_engineering.activation import empty_matrix, validate_matrix
from dexpi_engineering.routes import find_route


def drawing(sheet, direction, code="DEMO-L1", remote=None, medium="product", valve=False):
    equipment="SOURCE" if direction=="out" else "DESTINATION"
    items={equipment:{"cat":"equipment","kind":"tank","tag":"TA100100" if direction=="out" else "TA100200"},
           "OPC":{"cat":"connector","kind":None,"tag":None,"opc":{"direction":direction,"code":code,"drawing":remote}}}
    shell={equipment:{"poorten":[{"naam":"P","medium":medium,"xy":[0,0]}],"standen":{}},
           "OPC":{"poorten":[{"naam":"P","medium":medium,"xy":[20,0]}],"standen":{}}}
    def edge(id,a,ap,b,bp,geom):
        return {"id":id,"from":{"item":a,"port":ap},"to":{"item":b,"port":bp},"svc":medium,"dir":None,"geom":geom}
    if direction=="out" and valve:
        items["VALVE"]={"cat":"component","kind":"on_off_valve","tag":"YV100100"}
        shell["VALVE"]={"poorten":[{"naam":"L","medium":medium,"xy":[8,0]},{"naam":"R","medium":medium,"xy":[12,0]}],
                        "standen":{"open":[["L","R"]],"closed":[]}}
        edges=[edge("A",equipment,"P","VALVE","L",[[0,0],[8,0]]),edge("B","VALVE","R","OPC","P",[[12,0],[20,0]])]
    else:
        edges=[edge("A",equipment,"P","OPC","P",[[0,0],[20,0]])] if direction=="out" else [edge("A","OPC","P",equipment,"P",[[20,0],[0,0]])]
    return {"schema_version":1,"status":"draft","source_id":"fictional-"+sheet,
            "model":{"sheet":sheet,"items":items,"instruments":{},"conns":edges},
            "port_state_model":{"tekening":sheet,"items":shell,"verbindingen":[{"id":e["id"],"van":e["from"],"naar":e["to"],"medium":e["svc"],"richting":e["dir"]} for e in edges]},
            "supplied_context":{}}


def fixture(valve=False):
    return create("FICTIONAL", [drawing("A","out",remote="B",valve=valve),drawing("B","in",remote="A")])


def proposal(p, actions=None):
    if actions is None:
        c=candidates(p)[0]
        actions=[{"id":"L1","kind":"connect","out":c["out"],"in":c["in"],"note":"Reviewed fictional connector labels"}]
    return {"format":PATCH_FORMAT,"schema_version":1,"base_sha256":digest(p),"actions":actions}


def linked(valve=False):
    p=fixture(valve)
    return apply_links(p,proposal(p))


def matrix(p, state="open", conditional=False):
    m=empty_matrix(p)
    m["sequences"]=[{"id":"FILL","name":"Filling","step_tag":"Simulation.Step","steps":[{"number":20,"name":"Transfer","activations":[{"sheet":"A","item":"VALVE","state":state,"active":state=="open",**({"condition":"Interlock"} if conditional else {})}]}]}]
    return m


class ProjectTests(unittest.TestCase):
    def test_create_and_candidate_not_connected(self):
        p=fixture()
        self.assertEqual(len(candidates(p)),1)
        self.assertEqual(validate(p)["links"],0)
        self.assertEqual(validate(p)["sheets"],2)
    def test_apply_and_revision_bound(self):
        p=fixture()
        old=copy.deepcopy(p)
        pr=proposal(p)
        q=apply_links(p,pr)
        self.assertEqual(p,old)
        self.assertEqual(q["revision"],2)
        self.assertEqual(validate(q)["links"],1)
        self.assertEqual(candidates(q),[])
        with self.assertRaises(ValueError): apply_links(q,pr)
    def test_reject_medium_mismatch(self):
        p=create("P",[drawing("A","out"),drawing("B","in",medium="steam")])
        self.assertEqual(candidates(p),[])
        a={"id":"L","kind":"connect","out":endpoint("A","OPC","P"),"in":endpoint("B","OPC","P"),"note":"Test"}
        with self.assertRaises(ValueError): apply_links(p,proposal(p,[a]))
    def test_ambiguous_candidates(self):
        p=create("P",[drawing("A","out"),drawing("B","in"),drawing("C","in")])
        self.assertEqual(len(candidates(p)),2)
        self.assertTrue(all(c["ambiguous"] for c in candidates(p)))
    def test_reference_conflict_not_suggested(self):
        p=create("P",[drawing("A","out",remote="C"),drawing("B","in")])
        self.assertEqual(candidates(p),[])
    def test_no_double_link(self):
        p=linked()
        p=add_sheet(p,drawing("C","in"))
        a={"id":"L2","kind":"connect","out":endpoint("A","OPC","P"),"in":endpoint("C","OPC","P"),"note":"Test"}
        with self.assertRaises(ValueError): apply_links(p,proposal(p,[a]))
    def test_replace_requires_disconnect(self):
        p=linked()
        with self.assertRaises(ValueError): add_sheet(p,drawing("A","out"),replace=True)
        q=apply_links(p,proposal(p,[{"id":"L1","kind":"disconnect","note":"Revise drawing"}]))
        self.assertEqual(add_sheet(q,drawing("A","out"),replace=True)["revision"],4)
    def test_tampered_sheet_rejected(self):
        p=fixture()
        p["sheets"]["A"]["context"]["model"]["items"]["OPC"]["opc"]["code"]="changed"
        with self.assertRaises(ValueError): validate(p)
    def test_duplicate_sheet(self):
        with self.assertRaises(ValueError): create("P",[drawing("A","out"),drawing("A","in")])
    def test_duplicate_tag_not_collapsed(self):
        p=fixture()
        p["sheets"]["B"]["context"]["model"]["items"]["DESTINATION"]["tag"]="TA100100"
        p["sheets"]["B"]["sha256"]=digest(p["sheets"]["B"]["context"])
        self.assertIn("duplicate_tag_across_project",{f["code"] for f in validate(p)["findings"]})


class RouteTests(unittest.TestCase):
    start=endpoint("A","SOURCE","P")
    end=endpoint("B","DESTINATION","P")
    def test_route_requires_link(self):
        self.assertFalse(find_route(fixture(),self.start,self.end,"product")["found"])
        r=find_route(linked(),self.start,self.end,"product")
        self.assertTrue(r["found"])
        self.assertEqual([x["kind"] for x in r["path"]],["pipe","offpage","pipe"])
    def test_step_controls_internal_path(self):
        p=linked(True)
        self.assertFalse(find_route(p,self.start,self.end,"product")["found"])
        self.assertTrue(find_route(p,self.start,self.end,"product",matrix(p),[{"sequence":"FILL","step":20}])["found"])
        self.assertFalse(find_route(p,self.start,self.end,"product",matrix(p,"closed"),[{"sequence":"FILL","step":20}])["found"])
    def test_conditional_state_not_assumed(self):
        p=linked(True)
        r=find_route(p,self.start,self.end,"product",matrix(p,conditional=True),[{"sequence":"FILL","step":20}])
        self.assertFalse(r["found"])
        self.assertEqual(r["warnings"][0]["code"],"conditional_activation_not_evaluated")
    def test_stale_matrix(self):
        p=linked(True)
        m=matrix(p)
        p=add_sheet(p,drawing("C","in"))
        with self.assertRaises(ValueError): validate_matrix(p,m)
    def test_simultaneous_conflict(self):
        p=linked(True)
        m=matrix(p)
        s=copy.deepcopy(m["sequences"][0]);s["id"]="CIP";s["steps"][0]["activations"][0].update(state="closed",active=False)
        m["sequences"].append(s)
        with self.assertRaises(ValueError): find_route(p,self.start,self.end,"product",m,[{"sequence":"FILL","step":20},{"sequence":"CIP","step":20}])
    def test_wrong_medium(self):
        with self.assertRaises(ValueError): find_route(linked(),self.start,self.end,"steam")

class ProjectExportTests(unittest.TestCase):
    def test_native_reference_roundtrip(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dexpi_engineering.project_export import export_project
        with TemporaryDirectory() as t:
            out=Path(t)/"export"
            r=export_project(linked(True),out)
            self.assertEqual(r["roundtrip"]["offpage_references_checked"],2)
            self.assertEqual(r["roundtrip"]["pipes_checked"],3)
            self.assertEqual(r["roundtrip"]["mandatory_issues"],0)
            self.assertTrue((out/"draft-project.xml").is_file())
    def test_duplicate_tags_refused(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dexpi_engineering.project_export import export_project
        p=fixture()
        p["sheets"]["B"]["context"]["model"]["items"]["DESTINATION"]["tag"]="TA100100"
        p["sheets"]["B"]["sha256"]=digest(p["sheets"]["B"]["context"])
        with TemporaryDirectory() as t:
            out=Path(t)/"export"
            with self.assertRaises(ValueError): export_project(p,out)
            self.assertFalse(out.exists())

class ProjectEditorTests(unittest.TestCase):
    def test_local_editor_review_matrix_and_route(self):
        import json,re
        from http.client import HTTPConnection
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread
        from dexpi_engineering.project_editor import make_server
        p=linked(True)
        with TemporaryDirectory() as t:
            out=Path(t)/"review"
            with make_server(p,matrix(p),out,0) as server:
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                client=HTTPConnection("127.0.0.1",server.server_port,timeout=20)
                try:
                    client.request("GET","/")
                    response=client.getresponse();self.assertEqual(response.status,200)
                    html=response.read().decode()
                    token=json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',html).group(1))["session"]["token"]
                    def post(path,data,auth=token):
                        client.request("POST",path,json.dumps(data),{"Content-Type":"application/json","X-Review-Token":auth})
                        r=client.getresponse();return r.status,json.loads(r.read())
                    self.assertEqual(post("/save-matrix",matrix(p),"wrong")[0],403)
                    self.assertFalse(out.exists())
                    q={"start":endpoint("A","SOURCE","P"),"end":endpoint("B","DESTINATION","P"),"medium":"product","matrix":matrix(p),"selected":[{"sequence":"FILL","step":20}]}
                    status,r=post("/route",q)
                    self.assertEqual(status,200,r);self.assertTrue(r["result"]["found"])
                    self.assertFalse(out.exists())
                    self.assertEqual(post("/save-matrix",matrix(p))[0],200)
                    self.assertTrue((out/f"matrix-revision-{p['revision']}.json").exists())
                    self.assertEqual(post("/save-matrix",matrix(p))[0],400)
                    remove=proposal(p,[{"id":"L1","kind":"disconnect","note":"Fictional revision"}])
                    self.assertEqual(post("/apply-links",remove)[0],200)
                    self.assertEqual(post("/apply-links",remove)[0],400)
                    self.assertEqual(validate(p)["links"],1)
                finally:
                    client.close();server.shutdown();thread.join(timeout=10)
    def test_html_safe_embedded_data(self):
        from dexpi_engineering.project_editor import render
        p=fixture()
        p["project_id"]="</script><script>alert(1)</script>"
        self.assertNotIn("</script><script>alert(1)",render(p))

class RevisionTests(unittest.TestCase):
    def test_compare_link_and_add(self):
        from dexpi_engineering.revisions import compare
        old=fixture()
        new=apply_links(old,proposal(old))
        r=compare(old,new)
        self.assertEqual(r["links"]["added"],["L1"])
        self.assertTrue(r["direct_successor"])
        self.assertTrue(r["matrix_review_required"])
        latest=add_sheet(new,drawing("C","in"))
        self.assertEqual(compare(new,latest)["sheets"]["added"],["C"])
    def test_matrix_explicit_rebind_with_unchanged_referenced_sheet(self):
        from dexpi_engineering.revisions import rebind_matrix
        old=linked(True)
        m=matrix(old)
        new=add_sheet(old,drawing("C","in"))
        revised=rebind_matrix(old,new,m,"Reviewed unchanged fictional valve; recheck routes")
        self.assertEqual(revised["project_sha256"],digest(new))
        self.assertTrue(revised["review_provenance"]["routes_require_review"])
        self.assertEqual(m["project_sha256"],digest(old))
        self.assertEqual(validate_matrix(new,revised)["steps"],1)
    def test_rebind_refuses_changed_referenced_sheet(self):
        from dexpi_engineering.revisions import rebind_matrix
        old=linked(True)
        without=apply_links(old,proposal(old,[{"id":"L1","kind":"disconnect","note":"Revise fictional source"}]))
        altered=drawing("A","out",valve=True,remote="B");altered["source_id"]="fictional-A-v2"
        new=add_sheet(without,altered,replace=True)
        with self.assertRaises(ValueError): rebind_matrix(old,new,matrix(old),"Attempt to keep old matrix")
    def test_compare_changed_edge_and_object(self):
        from dexpi_engineering.revisions import compare
        old=fixture(True)
        altered=drawing("A","out",valve=True,remote="B")
        altered["model"]["items"]["VALVE"]["tag"]="YV100101"
        altered["model"]["conns"][0]["geom"]=[[0,0],[7,0],[8,0]]
        new=add_sheet(old,altered,replace=True)
        r=compare(old,new)["sheet_details"][0]
        self.assertEqual(r["objects"]["changed"],["VALVE"])
        self.assertEqual(r["connections"]["changed"],["A"])

class ObservationTests(unittest.TestCase):
    def test_compare_command_snapshot(self):
        from dexpi_engineering.observations import compare_snapshot, FORMAT
        p=linked(True);m=matrix(p)
        m["sequences"][0]["steps"][0]["activations"][0]["command_tag"]="Demo.ValveCommand"
        s={"format":FORMAT,"schema_version":1,"tags":{"Simulation.Step":20,"Demo.ValveCommand":True}}
        self.assertEqual(compare_snapshot(p,m,s)["counts"],{"match":1})
        s["tags"]["Demo.ValveCommand"]=False
        self.assertEqual(compare_snapshot(p,m,s)["counts"],{"mismatch":1})
        s["tags"]["Demo.ValveCommand"]=1
        self.assertEqual(compare_snapshot(p,m,s)["counts"],{"invalid_command_type":1})
    def test_unknown_step_and_conditional(self):
        from dexpi_engineering.observations import compare_snapshot, FORMAT
        p=linked(True);m=matrix(p,conditional=True)
        s={"format":FORMAT,"schema_version":1,"tags":{"Simulation.Step":20}}
        self.assertEqual(compare_snapshot(p,m,s)["counts"],{"conditional_not_evaluated":1})
        s["tags"]["Simulation.Step"]=99
        self.assertEqual(compare_snapshot(p,m,s)["findings"][0]["code"],"unknown_step_value")
