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
