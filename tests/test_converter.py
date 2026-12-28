import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

import ezdxf

from dexpi_engineering.extract import extract, inventory, load_rules
from dexpi_engineering.cli import main
from dexpi_engineering.report import report

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "examples/rules.json"
DEMO = ROOT / "examples/demo.dxf"


class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / "test.dxf"
        self.doc = ezdxf.readfile(DEMO)
        self.m = self.doc.modelspace()

    def convert(self):
        self.doc.saveas(self.file)
        return extract(self.file, RULES)

    def fresh(self):
        for entity in list(self.m):
            self.m.delete_entity(entity)

    def line(self, a, b, layer="PROCESS"):
        return self.m.add_line(a,b,dxfattribs={"layer":layer})

    def codes(self, result):
        return {f["code"] for f in result["findings"]}

    def test_demo_expected_counts_and_no_crossing(self):
        r = self.convert()
        self.assertEqual(r["status"], "draft")
        self.assertEqual(r["summary"], dict(objects=5,tagged_objects=5,pipes=5,candidate_links=7,findings=3,blocking_findings=0))
        utility = next(p for p in r["pipes"] if p["layer"]=="UTILITY")
        self.assertTrue(all(not ({l["a"],l["b"]}&set(utility["endpoints"])) for l in r["links"]))
        self.assertTrue(all(l["direction"] is None for l in r["links"]))

    def test_inspect(self):
        data = inventory(DEMO)
        self.assertEqual(data["entity_types"]["INSERT"],5)
        self.assertEqual({a for b in data["blocks"] for a in b["attributes"]},{"TAG"})

    def test_crossing_same_layer_never_connects(self):
        self.fresh()
        self.line((-10,0),(10,0))
        self.line((0,-10),(0,10))
        self.assertFalse(self.convert()["links"])

    def test_t_contact_blocked(self):
        self.fresh()
        self.line((-10,0),(10,0))
        self.line((0,0),(0,10))
        r=self.convert()
        self.assertIn("interior_contact",self.codes(r))
        self.assertFalse(r["links"])

    def test_three_endpoints_ambiguous(self):
        self.fresh()
        self.line((-10,0),(0,0))
        self.line((0,0),(10,0))
        self.line((0,0),(0,10))
        r=self.convert()
        self.assertIn("ambiguous_endpoint",self.codes(r))
        self.assertFalse(r["links"])

    def test_different_networks_do_not_snap(self):
        self.fresh()
        self.line((-10,0),(0,0))
        self.line((0,0),(10,0),"UTILITY")
        r=self.convert()
        self.assertIn("different_network_contact",self.codes(r))
        self.assertFalse(r["links"])

    def test_small_gap_and_polyline(self):
        self.fresh()
        self.m.add_lwpolyline([(-10,0),(-5,5),(0,0)],dxfattribs={"layer":"PROCESS"})
        self.line((0.05,0),(10,0))
        r=self.convert()
        self.assertEqual(len(r["links"]),1)
        self.assertAlmostEqual(r["links"][0]["distance"],0.05)
        self.assertEqual(len(r["pipes"][0]["vertices"]),3)

    def test_gap_outside_tolerance(self):
        self.fresh()
        self.line((-10,0),(0,0))
        self.line((0.11,0),(10,0))
        self.assertFalse(self.convert()["links"])

    def test_rotated_scaled_mirrored_block(self):
        self.fresh()
        self.m.add_blockref("PUMP",(10,20),dxfattribs={"rotation":90,"xscale":-2,"yscale":1}).add_auto_attribs({"TAG":"PU100100"})
        self.line((10,30),(10,40))
        r=self.convert()
        port=r["objects"][0]["ports"][0]
        self.assertEqual(port["name"],"in")
        self.assertAlmostEqual(port["point"][0],10)
        self.assertAlmostEqual(port["point"][1],30)
        self.assertEqual(len(r["links"]),1)

    def test_nonzero_block_base(self):
        self.fresh()
        self.doc.blocks.get("PUMP").block.dxf.base_point=(2,0,0)
        self.m.add_blockref("PUMP",(10,0)).add_auto_attribs({"TAG":"PU100100"})
        self.line((13,0),(20,0))
        r=self.convert()
        self.assertEqual(r["objects"][0]["ports"][1]["point"],[13,0])
        self.assertEqual(len(r["links"]),1)

    def test_duplicate_tag(self):
        self.m.add_blockref("PUMP",(150,0)).add_auto_attribs({"TAG":"pu-100100"})
        r=self.convert()
        self.assertIn("duplicate_tag",self.codes(r))
        self.assertGreater(r["summary"]["blocking_findings"],0)

    def test_tag_text_not_assigned_automatically(self):
        self.fresh()
        self.m.add_blockref("PUMP",(0,0))
        self.m.add_text("PU100100",dxfattribs={"insert":(0,10)})
        r=self.convert()
        self.assertIsNone(r["objects"][0]["tag"])
        self.assertIn("unassigned_text_tag",self.codes(r))

    def test_unknown_block(self):
        self.doc.blocks.new("UNMAPPED")
        self.m.add_blockref("UNMAPPED",(200,0))
        self.assertIn("unknown_block",self.codes(self.convert()))

    def test_duplicate_reversed_pipe(self):
        self.fresh()
        self.line((0,0),(10,0))
        self.line((10,0),(0,0))
        r=self.convert()
        self.assertIn("duplicate_pipe",self.codes(r))
        self.assertFalse(r["links"])

    def test_curve_rejected(self):
        self.fresh()
        self.m.add_lwpolyline([(0,0,0.5),(10,0,0)],format="xyb",dxfattribs={"layer":"PROCESS"})
        r=self.convert()
        self.assertIn("unsupported_pipe_geometry",self.codes(r))
        self.assertFalse(r["pipes"])

    def test_nonplanar_rejected(self):
        self.fresh()
        self.line((0,0,1),(10,0,1))
        self.assertIn("unsupported_pipe_geometry",self.codes(self.convert()))

    def test_paper_space_flagged(self):
        self.doc.layouts.new("Other").add_line((0,0),(20,0))
        self.assertIn("paper_space",self.codes(self.convert()))

    def test_config_bad_tolerance(self):
        rules=json.loads(RULES.read_text())
        rules["snap_tolerance"]=0
        path=self.root/"bad.json"; path.write_text(json.dumps(rules))
        with self.assertRaises(ValueError):
            load_rules(path)

    def test_report_escapes_names(self):
        r=self.convert()
        r["source"]["filename"]="<script>alert(1)</script>"
        self.assertNotIn("<script>",report(r))
        self.assertIn("&lt;script&gt;",report(r))

    def test_cli_no_overwrite(self):
        out=self.root/"out"
        args=["convert",str(DEMO),"--rules",str(RULES),"--out",str(out)]
        self.assertEqual(main(args),0)
        self.assertTrue((out/"draft-model.json").is_file())
        self.assertEqual(main(args),1)

    @unittest.skipUnless(importlib.util.find_spec("pydexpi"), "optional DEXPI adapter")
    def test_actual_dexpi_xml_and_inventory_shape(self):
        out=self.root/"out"
        self.assertEqual(main(["convert",str(DEMO),"--rules",str(RULES),"--out",str(out),"--dexpi-inventory"]),0)
        root=ET.parse(out/"draft-inventory.xml").getroot()
        self.assertEqual(root.tag,"Model")
        tags={s.text for p in root.iter("Data") if p.attrib.get("property") in {"TagName","PipingComponentName","ProcessInstrumentationFunctionNumber"} for s in p.findall("String")}
        self.assertEqual(tags,{"TA100100","PU100100","YV100100","WW100100","TT100100"})
        self.assertFalse(any(o.attrib.get("type","").endswith(".Pipe") for o in root.iter("Object")))
        self.assertEqual(json.loads((out/"draft-model.json").read_text())["dexpi_export"]["validation_issues"], [])

    @unittest.skipUnless(importlib.util.find_spec("pydexpi"), "optional DEXPI adapter")
    def test_reference_match_and_difference(self):
        from dexpi_engineering.dexpi import export_inventory
        from dexpi_engineering.reference import compare_reference
        original = self.convert()
        xml = self.root / "ref.xml"
        export_inventory(original, xml)
        r = compare_reference(original, xml)
        self.assertEqual(len(r["rows"]),5)
        self.assertTrue(all(row["status"]=="match" for row in r["rows"]))
        original["objects"][0]["dexpi_class"]="HeatExchanger"
        original["objects"].pop()
        r = compare_reference(original, xml)
        self.assertIn("class_difference", {row["status"] for row in r["rows"]})
        self.assertIn("missing_from_dxf", {row["status"] for row in r["rows"]})

    def test_blocking_export_refused_but_report_retained(self):
        self.m.add_blockref("PUMP",(150,0)).add_auto_attribs({"TAG":"PU100100"})
        self.doc.saveas(self.file)
        out=self.root/"out"
        self.assertEqual(main(["convert",str(self.file),"--rules",str(RULES),"--out",str(out),"--dexpi-inventory"]),2)
        self.assertFalse((out/"draft-inventory.xml").exists())
        self.assertTrue((out/"review.html").is_file())


if __name__ == "__main__":
    unittest.main()
