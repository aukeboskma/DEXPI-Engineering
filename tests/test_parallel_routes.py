"""Fictional ring and parallel-pipe regression cases."""
import unittest
from dexpi_engineering.project import create, endpoint
from dexpi_engineering.routes import find_route, edge_ref
from dexpi_engineering.activation import empty_matrix


def ring_context():
    s="RING"
    items={}
    shell={}
    def item(i,kind,ports,states=None):
        items[i]={"cat":"component" if kind=="on_off_valve" else "equipment","kind":kind,"tag":i}
        shell[i]={"poorten":[{"naam":p,"medium":"product","xy":xy} for p,xy in ports],"standen":states or {}}
    item("TA100100","tank",[("P",[0,0])])
    item("TA100200","tank",[("P",[100,0])])
    item("TA100300","tank",[("P",[20,40])])
    item("YV100100","on_off_valve",[("L",[35,20]),("R",[65,20])],{"open":[["L","R"]],"closed":[]})
    item("YV100200","on_off_valve",[("L",[35,-20]),("R",[65,-20])],{"open":[["L","R"]],"closed":[]})
    def end(i,p=None): return {"item":i,"port":p}
    connections=[]
    def edge(id,a,b,pts):
        connections.append({"id":id,"from":a,"to":b,"svc":"product","dir":None,"geom":pts})
    j1,j2=end("J:RING:1"),end("J:RING:2")
    edge("FEED",end("TA100100","P"),j1,[[0,0],[20,0]])
    edge("LEG1-A",j1,end("YV100100","L"),[[20,0],[20,20],[35,20]])
    edge("LEG1-B",end("YV100100","R"),j2,[[65,20],[80,20],[80,0]])
    edge("LEG2-A",j1,end("YV100200","L"),[[20,0],[20,-20],[35,-20]])
    edge("LEG2-B",end("YV100200","R"),j2,[[65,-20],[80,-20],[80,0]])
    edge("DEST",j2,end("TA100200","P"),[[80,0],[100,0]])
    edge("BRANCH",j1,end("TA100300","P"),[[20,0],[20,40]])
    # A ring attached at only one articulation point must not count as a second
    # source-to-destination route.
    edge("LOOP-A",j1,end("J:RING:3"),[[20,0],[5,15]])
    edge("LOOP-B",end("J:RING:3"),end("J:RING:4"),[[5,15],[5,-15]])
    edge("LOOP-C",end("J:RING:4"),j1,[[5,-15],[20,0]])
    rows=[{"id":e["id"],"van":e["from"],"naar":e["to"],"medium":e["svc"],"richting":e["dir"]} for e in connections]
    return {"schema_version":1,"status":"draft","source_id":"fictional-ring",
            "model":{"sheet":s,"items":items,"instruments":{},"conns":connections},
            "port_state_model":{"tekening":s,"items":shell,"verbindingen":rows},"supplied_context":{}}


def fixture():
    p=create("Fictional parallel network",[ring_context()])
    m=empty_matrix(p)
    steps=[]
    for number,leg1,leg2 in ((10,True,False),(20,False,True),(30,True,True),(40,False,False)):
        steps.append({"number":number,"name":f"Step {number}","activations":[
            {"sheet":"RING","item":item,"active":state,"state":"open" if state else "closed"}
            for item,state in (("YV100100",leg1),("YV100200",leg2))]})
    m["sequences"]=[{"id":"TRANSFER","name":"Fictional transfer","steps":steps}]
    return p,m


def ids(rows): return {r["id"] for r in rows if r["kind"]=="pipe"}

class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.p,self.m=fixture()
        self.start=endpoint("RING","TA100100","P");self.end=endpoint("RING","TA100200","P")
    def route(self,n,**kw):
        return find_route(self.p,self.start,self.end,"product",self.m,[{"sequence":"TRANSFER","step":n}],**kw)
    def test_both_legs_and_attached_loop(self):
        r=self.route(30)
        self.assertTrue(r["found"])
        self.assertEqual(r["route_count"],2)
        self.assertTrue(r["has_alternatives"])
        self.assertEqual(r["corridor_cycle_rank"],1)
        self.assertEqual(r["reachable_cycle_rank"],2)
        self.assertEqual(ids(r["route_edges"]),{"FEED","DEST","LEG1-A","LEG1-B","LEG2-A","LEG2-B"})
        self.assertEqual(ids(r["reachable_outside_route"]),{"BRANCH","LOOP-A","LOOP-B","LOOP-C"})
        self.assertEqual({frozenset(ids(p)) for p in r["routes"]},{frozenset({"FEED","DEST","LEG1-A","LEG1-B"}),frozenset({"FEED","DEST","LEG2-A","LEG2-B"})})
    def test_single_legs_and_closed(self):
        for step,leg in ((10,"LEG1"),(20,"LEG2")):
            r=self.route(step)
            self.assertEqual(r["route_count"],1)
            self.assertFalse(r["has_alternatives"])
            self.assertEqual(ids(r["route_edges"]),{"FEED","DEST",leg+"-A",leg+"-B"})
        r=self.route(40)
        self.assertFalse(r["found"])
        self.assertEqual(r["route_edges"],[])
        self.assertIn("FEED",ids(r["reachable_outside_route"]))
    def test_bounded_listing_does_not_truncate_coverage(self):
        r=self.route(30,max_routes=1)
        self.assertFalse(r["route_list_complete"])
        self.assertTrue(r["coverage_complete"])
        self.assertIsNone(r["route_count"])
        self.assertEqual(len(r["route_edges"]),6)
        self.assertTrue(self.route(30,search_budget=1)["coverage_complete"])
    def test_parallel_edges_between_same_junctions(self):
        c=ring_context()
        a={"item":"J:RING:1","port":None};b={"item":"J:RING:2","port":None}
        for id in ("DIRECT-1","DIRECT-2"):
            c["model"]["conns"].append({"id":id,"from":a,"to":b,"svc":"product","dir":None})
            c["port_state_model"]["verbindingen"].append({"id":id,"van":a,"naar":b,"medium":"product","richting":None})
        p=create("Fictional direct pipes",[c])
        r=find_route(p,self.start,self.end,"product")
        self.assertEqual(r["route_count"],2)
        self.assertTrue({"DIRECT-1","DIRECT-2"}<=ids(r["route_edges"]))
    def test_three_port_chamber_does_not_create_fake_cycle(self):
        c=ring_context()
        # Add unused third port to open group.
        c["port_state_model"]["items"]["YV100100"]["poorten"].append({"naam":"X","medium":"product","xy":[45,25]})
        c["port_state_model"]["items"]["YV100100"]["standen"]["open"]=[["L","R","X"]]
        p=create("Fictional chamber",[c])
        m=empty_matrix(p)
        m["sequences"]=self.m["sequences"]
        r=find_route(p,self.start,self.end,"product",m,[{"sequence":"TRANSFER","step":10}])
        self.assertEqual(r["route_count"],1)
        self.assertEqual(r["corridor_cycle_rank"],0)

def checks(m):
    def refs(*names): return [{"kind":"pipe","sheet":"RING","id":n} for n in names]
    m["route_checks"]=[{"id":"TRANSFER-ROUTES","name":"Reviewed parallel transfer",
        "start":endpoint("RING","TA100100","P"),"end":endpoint("RING","TA100200","P"),"medium":"product",
        "common_edges":refs("FEED","DEST"),"legs":[{"id":"leg1","name":"Leg 1","edges":refs("LEG1-A","LEG1-B")},
                                                {"id":"leg2","name":"Leg 2","edges":refs("LEG2-A","LEG2-B")}],
        "cases":[{"id":str(n),"selected_steps":[{"sequence":"TRANSFER","step":n}],"expected_legs":legs}
                 for n,legs in ((10,["leg1"]),(20,["leg2"]),(30,["leg1","leg2"]),(40,[]))]}]
    return m

class RouteCheckTests(unittest.TestCase):
    def test_all_steps_pass(self):
        from dexpi_engineering.route_checks import run_checks
        p,m=fixture()
        r=run_checks(p,checks(m))
        self.assertEqual(r["counts"],{"pass":4})
    def test_unintended_second_leg(self):
        from dexpi_engineering.route_checks import run_checks
        p,m=fixture()
        m["sequences"][0]["steps"][1]["activations"][0].update(active=True,state="open")
        r=run_checks(p,checks(m))
        self.assertEqual(r["counts"],{"pass":3,"fail":1})
        self.assertEqual({e["id"] for e in r["results"][1]["unexpected_edges"]},{"LEG1-A","LEG1-B"})
    def test_missing_leg_and_unknown_state(self):
        from dexpi_engineering.route_checks import run_checks
        p,m=fixture()
        m["sequences"][0]["steps"][0]["activations"][0].update(active=False,state="closed")
        r=run_checks(p,checks(m))
        self.assertEqual(r["results"][0]["status"],"fail")
        m["sequences"][0]["steps"][0]["activations"][0]["state"]=None
        r=run_checks(p,m)
        self.assertEqual(r["results"][0]["status"],"indeterminate")
    def test_no_overlap_and_existing_references(self):
        from dexpi_engineering.activation import validate_matrix
        p,m=fixture();checks(m)
        m["route_checks"][0]["legs"][0]["edges"].append(m["route_checks"][0]["common_edges"][0])
        with self.assertRaises(ValueError):validate_matrix(p,m)

class RingServerTests(unittest.TestCase):
    def test_route_checks_logs_and_audit_end_to_end(self):
        import json,re
        from http.client import HTTPConnection
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread
        from dexpi_engineering.project_editor import make_server
        from dexpi_engineering import eventlog
        p,m=fixture();checks(m)
        with TemporaryDirectory() as t:
            eventlog.configure(Path(t)/"logs")
            try:
                with make_server(p,m,Path(t)/"out",0) as server:
                    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                    client=HTTPConnection("127.0.0.1",server.server_port,timeout=20)
                    try:
                        client.request("GET","/")
                        r=client.getresponse();self.assertEqual(r.status,200)
                        token=json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',r.read().decode()).group(1))["session"]["token"]
                        def post(path,data,auth=token):
                            client.request("POST",path,json.dumps(data),{"Content-Type":"application/json","X-Review-Token":auth})
                            r=client.getresponse();return r.status,json.loads(r.read())
                        status,r=post("/route-checks",m)
                        self.assertEqual(status,200,r);self.assertEqual(r["result"]["counts"],{"pass":4})
                        self.assertEqual(post("/logs",{},"wrong")[0],403)
                        status,r=post("/logs",{"kind":"technical"})
                        self.assertEqual(status,200)
                        self.assertTrue(any(x["event"]=="route_case_checked" for x in r["result"]["records"]))
                        self.assertEqual(post("/save-matrix",m)[0],200)
                        status,r=post("/logs",{"kind":"audit"})
                        self.assertEqual(status,200)
                        self.assertEqual(r["result"]["records"][0]["event"],"matrix_saved")
                    finally:
                        client.close();server.shutdown();thread.join(timeout=10)
            finally:
                eventlog.close()
