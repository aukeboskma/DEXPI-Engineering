import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

import ezdxf

from dexpi_engineering.cad_view import cad_view


class CadViewTest(unittest.TestCase):
    def test_selectable_block_and_text(self):
        doc = ezdxf.new()
        block = doc.blocks.new("Valve")
        block.add_circle((0, 0), 2)
        space = doc.modelspace()
        insert = space.add_blockref("Valve", (10, 20))
        text = space.add_text("Test", dxfattribs={"insert": (20, 20)})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "drawing.dxf"
            doc.saveas(path)
            view = cad_view(path)
        root = ElementTree.fromstring(view["svg"])
        handles = {element.get("data-handle") for element in root.iter()}
        for entity in (insert, text):
            self.assertIn(entity.dxf.handle, handles)
            self.assertIn(entity.dxf.handle, view["labels"])
        self.assertAlmostEqual(view["bounds"][0], 8)
        self.assertLessEqual(view["bounds"][1], -22)

    def test_instance_attributes_have_independent_paths_and_visibility(self):
        doc = ezdxf.new()
        doc.layers.new("OFF").off()
        block = doc.blocks.new("Valve")
        block.add_circle((0, 0), 2)
        block.add_text("Shared")
        refs = []
        for x, layer in [(0, "0"), (30, "OFF")]:
            ref = doc.modelspace().add_blockref("Valve", (x, 0), dxfattribs={"layer":layer})
            ref.add_attrib("TAG", "V1", (x, 4))
            ref.add_attrib("SIZE", "25", (x, 8), dxfattribs={"layer":"OFF"})
            refs.append(ref)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "drawing.dxf"
            doc.saveas(path)
            view = cad_view(path)
        root = ElementTree.fromstring(view["svg"])
        handles = {p.get("data-handle") for p in root.iter()}
        self.assertEqual(len(view["labels"]), 6)
        for ref in refs:
            self.assertIn(ref.dxf.handle, handles)
            for attr in ref.attribs:
                key = attr.dxf.handle
                self.assertIn(key, handles)
                self.assertEqual(view["labels"][key], [
                    "ATTRIB", attr.dxf.tag, attr.dxf.text, f"Block #{ref.dxf.handle}"])
                self.assertEqual(key in view["hidden"], ref is refs[1] or attr.dxf.tag == "SIZE")
