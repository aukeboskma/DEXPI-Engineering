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
            html=out.read_text()
            self.assertIn("DEXPI Engineering",html)
            self.assertNotIn("</script><script>alert(1)",html)
            with self.assertRaises(FileExistsError): write_editor(out,self.c,ledger)
