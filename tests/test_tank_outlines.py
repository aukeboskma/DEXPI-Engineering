"""Fictional geometry only."""
import json
from pathlib import Path
import tempfile
import unittest

import ezdxf

from dexpi_engineering.cad_view import cad_view
from dexpi_engineering.dxf_import import to_context
from dexpi_engineering.extract import extract
from dexpi_engineering.import_wizard import TEMPLATE
from dexpi_engineering.tank_outlines import outlines


class TankOutlineTests(unittest.TestCase):
    def setUp(self):
        self.doc = ezdxf.new()
        self.m = self.doc.modelspace()

    def shell(self, x, split=False):
        for start,end in [((x,0),(x,30)), ((x+12,30),(x,30)), ((x+12,0),(x+12,30))]:
            self.m.add_line(start,end)
        self.m.add_line((x,0),(x+(4 if split else 12),0))
        if split:
            self.m.add_line((x+12,0),(x+8,0))

    def test_explicit_rule_reuses_ports_and_preserves_sources(self):
        self.shell(0)
        self.shell(40)
        self.shell(80,True)
        self.m.add_line((12,10),(25,10),dxfattribs={"layer":"PROCESS"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"drawing.dxf"
            rules = path.with_suffix(".json")
            self.doc.saveas(path)
            view = cad_view(path)
            candidates = [v for v in view["labels"].values() if v[0]=="TANK CANDIDATE"]
            self.assertEqual(len(candidates),3)
            rules.write_text(json.dumps(TEMPLATE))
            self.assertFalse(extract(path,rules)["objects"])
            name = next(v[1] for v in candidates if v[1].endswith("closed"))
            rule = {"class":"Tank","ports":{"out":[12,10]}}
            rules.write_text(json.dumps(dict(TEMPLATE,blocks={name:rule})))
            draft = extract(path,rules)
            first,second = draft["objects"]
            self.assertEqual(len(first["source_handles"]),4)
            self.assertEqual(second["ports"][0]["point"],[52,10])
            model = to_context(draft,"Sheet")["model"]
            self.assertEqual(model["conns"][0]["from"]["item"],first["id"])
            self.assertEqual(model["items"][first["id"]]["bb"],[0,0,12,30])

    def test_excluded_incomplete_and_duplicate_walls(self):
        self.shell(0)
        self.assertFalse(outlines(self.m,{"0"}))
        self.m.add_line((0,0),(0,30))
        self.assertFalse(outlines(self.m,set()))
        self.m.add_line((40,0),(40,30))
        self.m.add_line((52,0),(52,30))
        self.assertFalse(outlines(self.m,set()))
