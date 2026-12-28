"""Standalone labels must not override attributes or competing objects."""
import json
from pathlib import Path
import tempfile
import unittest

import ezdxf

from dexpi_engineering.extract import extract
from dexpi_engineering.import_wizard import TEMPLATE
from dexpi_engineering.dxf_import import to_context


class TextTagTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"drawing.dxf"
        self.doc = ezdxf.new()
        self.m = self.doc.modelspace()
        self.doc.blocks.new("VALVE")
        self.v = self.m.add_blockref("VALVE",(0,0))
        self.config = dict(blocks=["VALVE"],prefixes=["XV"],layers=["Labels"],
                           max_distance=12,margin=2)
        self.rules = dict(TEMPLATE,text_tag_rules=[self.config])

    def label(self,text="XV101",x=1):
        return self.m.add_text(text,dxfattribs={"height":1,"layer":"Labels","insert":(x,1)})

    def draft(self):
        self.doc.saveas(self.path)
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.rules))
        return extract(self.path,path)

    def test_opt_in_and_traceability(self):
        label = self.label()
        draft = self.draft()
        obj, = draft["objects"]
        self.assertEqual(obj["tag_source"]["handle"],label.dxf.handle)
        self.assertEqual(to_context(draft,"A")["model"]["items"][obj["id"]]["tag"],"XV101")
        self.assertEqual([f["code"] for f in draft["findings"] if "tag" in f["code"]],["review_text_tag"])
        self.rules.pop("text_tag_rules")
        self.assertIsNone(self.draft()["objects"][0]["tag"])

    def test_competing_blocks_even_when_prefix_differs(self):
        self.label()
        self.doc.blocks.new("SECOND")
        self.m.add_blockref("SECOND",(2,0))
        self.rules["blocks"] = dict(TEMPLATE["blocks"],SECOND=TEMPLATE["blocks"]["VALVE"])
        self.assertFalse(any(o["tag"] for o in self.draft()["objects"]))

    def test_duplicate_and_attribute_priority(self):
        self.label()
        self.label("xv-101",80)
        self.assertIsNone(self.draft()["objects"][0]["tag"])
        self.v.add_attrib("TAG","XV102")
        self.assertEqual(self.draft()["objects"][0]["tag"],"XV102")

    def test_mtext_and_exclusions(self):
        self.m.add_mtext("XV201",dxfattribs={"insert":(0,2),"char_height":1,"layer":"Labels"})
        self.assertEqual(self.draft()["objects"][0]["tag"],"XV201")
        self.rules["ignore_layers"]=["labels"]
        self.assertIsNone(self.draft()["objects"][0]["tag"])

    def test_ambiguous_labels_and_invalid_distance(self):
        self.label()
        self.label("XV202",2)
        self.assertIsNone(self.draft()["objects"][0]["tag"])
        self.config["margin"]=0
        with self.assertRaises(ValueError):
            self.draft()
