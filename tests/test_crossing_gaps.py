"""Fictional interrupted pipes and optional nozzles."""
import json
from pathlib import Path
import tempfile
import unittest

import ezdxf

from dexpi_engineering.dxf_import import to_context
from dexpi_engineering.extract import extract
from dexpi_engineering.import_wizard import TEMPLATE


class CrossingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"drawing.dxf"
        self.doc = ezdxf.new()
        self.m = self.doc.modelspace()
        self.rules = dict(TEMPLATE,pipe_layers={"A":"water","B":"water","C":"steam"})

    def line(self,a,b,layer="A"):
        return self.m.add_line(a,b,dxfattribs={"layer":layer})

    def read(self):
        rules = self.path.with_suffix(".json")
        rules.write_text(json.dumps(self.rules))
        self.doc.saveas(self.path)
        return extract(self.path,rules)

    def test_opt_in_and_two_crossings(self):
        self.line((0,0),(10,0))
        self.line((24,0),(14,0))
        self.line((28,0),(40,0))
        self.line((12,-10),(12,10),"C")
        self.line((26,10),(26,-10),"C")
        self.assertFalse(self.read()["links"])
        self.rules["crossing_gap_length"] = 4
        draft = self.read()
        self.assertEqual(len(draft["links"]),2)
        self.assertTrue(all(link["status"]=="candidate" for link in draft["links"]))
        model = to_context(draft,"sheet")["model"]
        self.assertEqual(len(model["unresolved"]),6)
        a,b,c,d,e = model["conns"]
        self.assertEqual(a["to"],b["to"])
        self.assertEqual(b["from"],c["from"])
        self.assertEqual(b["geom"][0],c["geom"][0])
        self.assertEqual(a["geom"][-1],b["geom"][-1])
        self.assertEqual(d["geom"],[[12,-10],[12,10]])
        self.assertEqual(e["geom"],[[26,10],[26,-10]])

    def test_vertical_requires_one_centered_crossing_and_clear_gap(self):
        self.rules["crossing_gap_length"] = 4
        self.line((1,10),(1,0))
        upper = self.line((1,14),(1,30))
        self.assertFalse(self.read()["links"])
        self.line((-5,12),(5,12),"C")
        self.assertEqual(len(self.read()["links"]),1)
        upper.dxf.layer = "B"
        self.assertFalse(self.read()["links"])
        upper.dxf.layer = "A"
        extra = self.line((-5,11),(5,11),"C")
        self.assertFalse(self.read()["links"])
        self.m.delete_entity(extra)
        self.doc.blocks.new("UNMAPPED")
        self.m.add_blockref("UNMAPPED",(1,12))
        self.assertFalse(self.read()["links"])

    def test_instance_ports_do_not_block_an_unrelated_pipe(self):
        self.doc.blocks.new("BODY")
        self.m.add_blockref("BODY",(0,0))
        self.line((-10,0),(-2,0))
        self.line((2,-5),(2,5))
        rule = {"class":"OperatedValve","ports":{"L":[-2,0],"R":[2,0]},
                "endpoint_ports_only":True}
        self.rules["blocks"] = {"BODY":rule}
        draft = self.read()
        self.assertEqual([p["name"] for p in draft["objects"][0]["ports"]],["L"])
        self.assertEqual(len(draft["links"]),1)
        rule["states"] = {"open":[["L","R"]]}
        with self.assertRaises(ValueError):
            self.read()
