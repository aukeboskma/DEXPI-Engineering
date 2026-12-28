"""Fictional port-level examples only; no plant source data."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from dexpi_engineering.topology_adapter import bridge, export_topology


def fixture():
    items={
        "TA100100":{"tag":"TA100100","kind":"tank","cat":"equipment"},
        "YV100100":{"tag":"YV100100","kind":"on_off_valve","cat":"component"},
        "PU100100":{"tag":"PU100100","kind":"centrifugal_pump","cat":"equipment"},
    }
    shell={
        i:{"poorten":[{"naam":n,"medium":"product","xy":[j,0]} for j,n in enumerate(names)],
            "standen":{"open":[names]}}
        for i,names in [("TA100100",["B"]),("YV100100",["L","R"]),("PU100100",["L","R"])]
    }
    def edge(id,a,ap,b,bp,medium="product"):
        return {"id":id,"from":{"item":a,"port":ap},"to":{"item":b,"port":bp},"svc":medium,"dir":None}
    edges=[
        edge("C1","TA100100","B","YV100100","L"),
        edge("C2","YV100100","R","PU100100","L"),
        edge("C3","PU100100","R","OPEN:TEST:X",None),
        edge("C4","TT100100","signaal","YV100100","ACT","signal")]
    s={"tekening":"TEST","items":shell,"verbindingen":[{"id":e["id"],"van":e["from"],"naar":e["to"],"medium":e["svc"],"richting":e["dir"]} for e in edges]}
    m={"sheet":"TEST","items":items,"instruments":{"TT100100":{"location":"field"}},"conns":edges}
    return m,s


@unittest.skipUnless(importlib.util.find_spec("pydexpi"),"optional pyDEXPI")
class TopologyTests(unittest.TestCase):
    def test_roundtrip(self):
        m,s=fixture()
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"out"
            r=export_topology(m,s,"test",out,{"plc":{"steps":[]}})
            self.assertEqual(r["summary"]["physical_connections"],3)
            self.assertEqual(r["summary"]["mapped_full"],2)
            self.assertEqual(r["summary"]["mapped_partial"],1)
            self.assertEqual(r["summary"]["signals_sidecar"],1)
            self.assertEqual(r["roundtrip"]["mandatory_issues"],0)
            self.assertEqual(r["roundtrip"]["pipes_checked"],3)
            data=json.loads((out/"process-context.json").read_text())
            self.assertEqual(data["model"],m)
            self.assertEqual(data["port_state_model"],s)

    def test_inconsistent_shell_refused(self):
        m,s=fixture()
        s=copy.deepcopy(s)
        s["verbindingen"][0]["van"]["port"]="NOT_THE_PORT"
        with self.assertRaises(ValueError):
            bridge(m,s,"test")

    def test_duplicate_tag_refused(self):
        m,s=fixture()
        m["items"]["PU100100"]["tag"]="TA-100100"
        with self.assertRaises(ValueError):
            bridge(m,s,"test")

    def test_shared_port_reported(self):
        m,s=fixture()
        m["conns"][1]["from"]["port"]="L"
        # fixture shell edges share original dict identity; explicitly set both
        s["verbindingen"][1]["van"]["port"]="L"
        _,r=bridge(m,s,"test")
        self.assertIn("shared_port_multiple_connections",{x["code"] for x in r["findings"]})

    def test_unknown_connector_not_guessed(self):
        m,s=fixture()
        m["items"]["OPC_A"]={"tag":None,"kind":None,"cat":"connector","opc":{"direction":None}}
        s["items"]["OPC_A"]={"poorten":[{"naam":"P","medium":"product"}]}
        m["conns"][2]["to"]={"item":"OPC_A","port":"P"}
        s["verbindingen"][2]["naar"]=m["conns"][2]["to"]
        _,r=bridge(m,s,"test")
        self.assertEqual(r["summary"]["excluded_connectors"],1)
        self.assertEqual(r["summary"]["mapped_partial"],1)

    def test_known_connector_retained(self):
        m,s=fixture()
        m["items"]["OPC_A"]={"tag":None,"kind":None,"cat":"connector","opc":{"direction":"out","code":"A"}}
        s["items"]["OPC_A"]={"poorten":[{"naam":"P","medium":"product"}]}
        m["conns"][2]["to"]={"item":"OPC_A","port":"P"}
        s["verbindingen"][2]["naar"]=m["conns"][2]["to"]
        with tempfile.TemporaryDirectory() as t:
            r=export_topology(m,s,"test",Path(t)/"out")
            self.assertEqual(r["summary"]["mapped_full"],3)
            self.assertEqual(r["objects"]["OPC_A"]["class"],"FlowOutPipeOffPageConnector")


if __name__=="__main__":
    unittest.main()
