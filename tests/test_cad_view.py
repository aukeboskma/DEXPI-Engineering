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
