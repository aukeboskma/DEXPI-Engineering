"""Fictional library edits use the same validation as the DXF importer."""
import unittest
from dexpi_engineering.import_wizard import TEMPLATE
from dexpi_engineering.model_editor import edit_definition


class ModelEditorTests(unittest.TestCase):
    def test_ports_media_and_states(self):
        model = edit_definition(TEMPLATE,"VALVE","L -4 0 product\nR 4 0 hot water",
                                "Open = L,R\nClosed =")
        self.assertEqual(model["port_media"]["R"],"hot water")
        self.assertEqual(model["states"],{"Open":[["L","R"]],"Closed":[]})
        self.assertIn("left",TEMPLATE["blocks"]["VALVE"]["ports"])

    def test_bad_edits_are_rejected(self):
        for ports,states in [("A 1 2","Open = A,B"),("A 1 2\nA 3 4",""),("A nan 0","")]:
            with self.assertRaises(ValueError):
                edit_definition(TEMPLATE,"VALVE",ports,states)
