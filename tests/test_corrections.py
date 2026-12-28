"""Fictional connection review and strict XML round trips."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from dexpi_engineering.corrections import apply, projection, validate_and_export
from dexpi_engineering.connection_editor import write_editor
from dexpi_engineering.topology_adapter import export_topology

def fixture():
    items = {name: {"tag":name,"cat":"equipment","kind":"tank"}
             for name in ("TA100100","TA100200","TA100300","TA100400","TA100500")}
    shell = {name: {"poorten":[{"naam":"P","medium":"product","xy":xy}],"standen":{}}
             for name,xy in zip(items,[[0,0],[20,0],[0,20],[20,20],[10,10]])}
    def edge(id,a,b,pts,medium="product"):
        def end(i): return {"item":i,"port":None if i.startswith("OPEN:") else "P"}
        return {"id":id,"from":end(a),"to":end(b),"svc":medium,"geom":pts,"dir":"afgeleid","dn":None,"line_no":None}
    edges = [edge("A","TA100100","OPEN:TEST:X",[[8,0],[0,0]]),
             edge("B","OPEN:TEST:Y","TA100200",[[12,0],[20,0]]),
             edge("C","TA100300","TA100400",[[0,20],[20,20]])]
    model={"sheet":"TEST","items":items,"instruments":{},"conns":edges,"unresolved":[["X",[8,0]],["Y",[12,0]]]}
    state={"tekening":"TEST","items":shell,"verbindingen":[{"id":e["id"],"van":e["from"],"naar":e["to"],"medium":e["svc"],"richting":e["dir"]} for e in edges]}
    return {"schema_version":1,"status":"draft","source_id":"fictional","model":model,"port_state_model":state,"supplied_context":{"plc":{"steps":[1,2]}}}

def proposal(c, target=None, source="A|to", kind="connect"):
    p = projection(c)
    return {**{k:p[k] for k in ("format","schema_version","sheet","source_id","base_sha256")},
            "status":"proposed","actions":[{"id":"a","kind":kind,"source":source,"target":target,"note":"Verified on fictional drawing","waypoints":[]}]}

class CorrectionTests(unittest.TestCase):
    def setUp(self): self.c=fixture()
    def test_optional_connection_note(self):
        for target in ({"kind":"open","id":"B|from"}, {"kind":"pipe","id":"C","segment":0,"t":.5}):
            p = proposal(self.c,target)
            del p["actions"][0]["note"]
            apply(self.c,p)
        with self.assertRaises(ValueError):
            apply(self.c,proposal(self.c,kind="intentional") | {"actions":[
                {"id":"a","source":"A|to","kind":"intentional","note":""}]})

    def test_split_preserves_open_end_and_disposition(self):
        p = proposal(self.c,{"kind":"pipe","id":"A","segment":0,"t":.5},source="B|from")
        p["actions"].append({"id":"b","kind":"intentional","source":"A|to","note":"Spare"})
        revised, _ = apply(self.c,p)
        end, = projection(revised)["opens"]
        self.assertEqual(end["xy"], [8,0])
        self.assertEqual(end["intentional"], "Spare")
        self.assertNotEqual(end["edge"], "A")

    def test_both_ends_of_reversed_middle_segment_keep_extensions(self):
        c = self.c
        middle = c["model"]["conns"][2]
        middle.update(geom=[[11,0],[9,0]], **{"from":{"item":"OPEN:TEST:M","port":None},
                                              "to":{"item":"OPEN:TEST:N","port":None}})
        c["model"]["unresolved"].extend([["M",[9,0]],["N",[11,0]]])
        c["port_state_model"]["verbindingen"][2].update(van=middle["from"],naar=middle["to"])
        p = proposal(c,{"kind":"open","id":"A|to"},source="C|from")
        p["actions"].append({"id":"b","kind":"connect","source":"C|to",
                             "target":{"kind":"open","id":"B|from"}})
        for _ in range(2):
            revised,_ = apply(c,p)
            self.assertEqual(revised["model"]["conns"][2]["geom"],[[8,0],[9,0],[11,0],[12,0]])
            self.assertFalse(projection(revised)["opens"])
            p["actions"].reverse()
        with self.assertRaises(ValueError):
            apply(c,proposal(c,{"kind":"open","id":"C|to"},source="C|from"))

    def test_unassigned_dxf_port_requires_explicit_medium(self):
        item = "TA100500"
        self.c["supplied_context"] = {"dxf_import":{"objects":[{"id":item,"ports":[{"name":"P"}]}]}}
        port = self.c["port_state_model"]["items"][item]["poorten"][0]
        port["medium"] = "unknown"
        t = {"kind":"port","item":item,"port":"P"}
        with self.assertRaises(ValueError):
            apply(self.c,proposal(self.c,t))
        t["assign_medium"] = "product"
        revised,_ = apply(self.c,proposal(self.c,t))
        self.assertEqual(revised["port_state_model"]["items"][item]["poorten"][0]["medium"],"product")
        self.assertEqual(port["medium"],"unknown")
        port["medium"] = "water"
        with self.assertRaises(ValueError):
            apply(self.c,proposal(self.c,t))

    def test_reverse_orientation(self):
        r=projection(self.c)
        self.assertEqual(r["edges"][0]["points"],[[0,0],[8,0]])
        self.assertTrue(r["opens"][0]["editable"])
    def test_attach_and_preserve(self):
        original=copy.deepcopy(self.c)
        r,a=apply(self.c,proposal(self.c,{"kind":"port","item":"TA100500","port":"P"}))
        self.assertEqual(r["model"]["conns"][0]["geom"],[[0,0],[8,0],[10,10]])
        self.assertEqual(r["model"]["conns"][0]["to"]["item"],"TA100500")
        self.assertEqual(r["model"]["unresolved"],[["Y",[12,0]]])
        self.assertEqual(self.c,original)
        self.assertEqual(r["supplied_context"],original["supplied_context"])
        self.assertTrue(r["review_provenance"]["supplied_context_requires_review"])
    def test_open_join(self):
        r,_=apply(self.c,proposal(self.c,{"kind":"open","id":"B|from"}))
        a,b=r["model"]["conns"][:2]
        self.assertEqual(a["to"],b["from"])
        self.assertEqual(a["geom"][-1],b["geom"][0])
        self.assertEqual(r["model"]["unresolved"],[])
    def test_branch_strict_roundtrip(self):
        p=proposal(self.c,{"kind":"pipe","id":"C","segment":0,"t":.5})
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"out"
            report=validate_and_export(self.c,p,out)
            self.assertEqual(report["roundtrip"]["mandatory_issues"],0)
            self.assertEqual(report["after"]["physical_connections"],4)
            self.assertEqual(report["after"]["mapped_partial"],1)
            r=json.loads((out/"process-context.json").read_text())
            self.assertEqual(r["model"]["conns"][0]["to"],r["model"]["conns"][2]["to"])
            self.assertEqual(r["model"]["conns"][2]["id"],"C")
            self.assertTrue((out/"draft-topology.xml").exists())
            with self.assertRaises(ValueError): validate_and_export(self.c,p,out)
    def test_intentional_retains_open(self):
        r,_=apply(self.c,proposal(self.c,kind="intentional"))
        self.assertEqual(r["model"]["conns"],self.c["model"]["conns"])
        self.assertTrue(projection(r)["opens"][0]["intentional"])
    def test_stale(self):
        p=proposal(self.c,kind="intentional")
        self.c["supplied_context"]["plc"]["steps"].append(3)
        with self.assertRaises(ValueError): apply(self.c,p)
    def test_unavailable_port(self):
        with self.assertRaises(ValueError):
            apply(self.c,proposal(self.c,{"kind":"port","item":"TA100200","port":"P"}))
    def test_wrong_medium(self):
        self.c["port_state_model"]["items"]["TA100500"]["poorten"][0]["medium"]="steam"
        with self.assertRaises(ValueError):
            apply(self.c,proposal(self.c,{"kind":"port","item":"TA100500","port":"P"}))
    def test_branch_endpoint(self):
        with self.assertRaises(ValueError): apply(self.c,proposal(self.c,{"kind":"pipe","id":"C","segment":0,"t":0}))
    def test_conflict(self):
        p=proposal(self.c,{"kind":"open","id":"B|from"})
        p["actions"].append({"id":"b","kind":"intentional","source":"B|from","note":"Conflict"})
        with self.assertRaises(ValueError): apply(self.c,p)
    def test_ambiguous_geometry(self):
        self.c["model"]["conns"][0]["geom"]=[[100,100],[120,120]]
        self.assertFalse(projection(self.c)["opens"][0]["editable"])
        with self.assertRaises(ValueError): apply(self.c,proposal(self.c,{"kind":"open","id":"B|from"}))
    def test_invalid_no_output(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"out"
            with self.assertRaises(ValueError):
                validate_and_export(self.c,proposal(self.c,{"kind":"pipe","id":"C","segment":0,"t":2}),out)
            self.assertFalse(out.exists())
    def test_editor_escaped(self):
        self.c["model"]["items"]["TA100100"]["description"]="</script><script>alert(1)</script>"
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"editor.html"
            ledger=export_topology(self.c["model"],self.c["port_state_model"],"fictional",Path(t)/"base")
            write_editor(out,self.c,ledger)
            html=out.read_text(encoding="utf-8")
            self.assertIn("DEXPI Engineering",html)
            self.assertNotIn("</script><script>alert(1)",html)
            with self.assertRaises(FileExistsError): write_editor(out,self.c,ledger)

class LocalEditorTests(unittest.TestCase):
    def test_loopback_validation_apply_and_token(self):
        from dexpi_engineering.local_editor import make_server
        from threading import Thread
        from http.client import HTTPConnection
        import re
        c=fixture()
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"corrected"
            ledger=export_topology(c["model"],c["port_state_model"],c["source_id"],Path(t)/"base")
            with make_server(c,ledger,[],out,0) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    client=HTTPConnection("127.0.0.1",server.server_port,timeout=20)
                    client.request("GET","/")
                    response=client.getresponse()
                    self.assertEqual(response.status,200)
                    html=response.read().decode()
                    token=json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',html).group(1))["session"]["token"]
                    body=json.dumps(proposal(c,{"kind":"open","id":"B|from"}))
                    def post(path,token):
                        client.request("POST",path,body,{"Content-Type":"application/json","X-Review-Token":token})
                        r=client.getresponse()
                        return r.status,json.loads(r.read())
                    for _ in range(3):
                        self.assertEqual(post("/apply","invalid")[0],403)
                    self.assertEqual(post("/unknown",token)[0],404)
                    self.assertFalse(out.exists())
                    status,data=post("/validate",token)
                    self.assertEqual(status,200,data)
                    self.assertEqual(data["result"]["roundtrip"]["mandatory_issues"],0)
                    self.assertFalse(out.exists())
                    status,data=post("/apply",token)
                    self.assertEqual(status,200,data)
                    self.assertTrue(data["saved"])
                    self.assertTrue((out/"draft-topology.xml").exists())
                    self.assertEqual(post("/apply",token)[0],400)
                    client.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=10)

class FurtherCorrectionTests(unittest.TestCase):
    def test_from_side_extension_with_waypoints(self):
        c=fixture()
        p=proposal(c,{"kind":"port","item":"TA100500","port":"P"},source="B|from")
        p["actions"][0]["waypoints"]=[[12,6],[10,6]]
        r,_=apply(c,p)
        self.assertEqual(r["model"]["conns"][1]["geom"],[[10,10],[10,6],[12,6],[12,0],[20,0]])
    def test_duplicate_action_and_conflicting_pipe(self):
        c=fixture()
        p=proposal(c,{"kind":"pipe","id":"C","segment":0,"t":.5})
        p["actions"].append({"id":"b","kind":"connect","source":"B|from","target":{"kind":"pipe","id":"C","segment":0,"t":.8},"note":"Fictional second branch","waypoints":[]})
        with self.assertRaises(ValueError): apply(c,p)
    def test_audit_and_pending_context_preserved_in_next_revision(self):
        c=fixture()
        r,_=apply(c,proposal(c,{"kind":"port","item":"TA100500","port":"P"}))
        s,_=apply(r,proposal(r,source="B|from",kind="intentional"))
        self.assertTrue(s["review_provenance"]["supplied_context_requires_review"])
        self.assertEqual(s["review_provenance"]["prior_revision"],r["review_provenance"])
    def test_invalid_finite_coordinates(self):
        c=fixture()
        p=proposal(c,{"kind":"port","item":"TA100500","port":"P"})
        p["actions"][0]["waypoints"]=[[float("nan"),0]]
        with self.assertRaises(ValueError): apply(c,p)
    def test_inconsistent_shell_refused_before_application(self):
        c=fixture()
        c["port_state_model"]["verbindingen"][0]["richting"]="different"
        with self.assertRaises(ValueError): apply(c,proposal(c,kind="intentional"))
