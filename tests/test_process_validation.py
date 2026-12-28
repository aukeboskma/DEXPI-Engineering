"""Fictional workbook, simultaneous, segregation and offline replay regressions."""
import io
import unittest
from copy import deepcopy
from openpyxl import load_workbook
from test_parallel_routes import fixture, checks, ring_context, ids
from dexpi_engineering.project import endpoint, create
from dexpi_engineering.activation import empty_matrix, validate_matrix, selections
from dexpi_engineering.workbook import export_workbook, import_workbook
from dexpi_engineering.feedback import compare_feedback
from dexpi_engineering.isolation import run_isolation
from dexpi_engineering.replay import parse_csv, run_replay
from dexpi_engineering.routes import find_route


def mapped():
    p, m = fixture()
    m["sequences"][0]["step_tag"] = "Demo.Step"
    m["feedback_mappings"] = []
    for i, item in enumerate(("YV100100", "YV100200"), 1):
        m["feedback_mappings"].append({"sheet": "RING", "item": item, "states": {"open": f"Demo.V{i}.Open", "closed": f"Demo.V{i}.Closed"}})
        for st in m["sequences"][0]["steps"]:
            st["activations"][i-1]["command_tag"] = f"Demo.V{i}.Cmd"
    return p, m


def snapshot(step=30, second=True):
    return {"format": "dexpi-tag-snapshot", "schema_version": 1,
            "tags": {"Demo.Step": step, "Demo.V1.Cmd": True, "Demo.V2.Cmd": True,
                     "Demo.V1.Open": True, "Demo.V1.Closed": False,
                     "Demo.V2.Open": second, "Demo.V2.Closed": not second}}


def rule(start=None, end=None):
    return {"id": "segregation", "name": "Product / cleaning isolation",
            "start": start or endpoint("RING", "TA100100", "P"), "end": end or endpoint("RING", "TA100200", "P"),
            "cases": [{"id": str(n), "selected_steps": [{"sequence": "TRANSFER", "step": n}]} for n in (30, 40)]}


class WorkbookTests(unittest.TestCase):
    def edit(self, data, sheet, cell, value):
        wb = load_workbook(io.BytesIO(data))
        wb[sheet][cell] = value
        out = io.BytesIO()
        wb.save(out); wb.close()
        return out.getvalue()

    def test_roundtrip_with_review_and_feedback(self):
        p, m = mapped()
        checks(m); m["isolation_checks"] = [rule()]
        self.assertEqual(import_workbook(p, export_workbook(p, m)), m)

    def test_template_and_exact_revision(self):
        p, _ = fixture()
        w = export_workbook(p)
        self.assertEqual(import_workbook(p, w), empty_matrix(p))
        with self.assertRaisesRegex(ValueError, "revision"):
            import_workbook(p, self.edit(w, "Project", "B4", "wrong"))

    def test_formula_and_boolean_validation(self):
        p, m = mapped(); w = export_workbook(p, m)
        with self.assertRaisesRegex(ValueError, "formula"):
            import_workbook(p, self.edit(w, "Activations", "E2", "=TRUE()"))
        with self.assertRaisesRegex(ValueError, "TRUE/FALSE"):
            import_workbook(p, self.edit(w, "Activations", "E2", 1))

    def test_tag_text_is_not_formula(self):
        p, m = mapped(); m["sequences"][0]["step_tag"] = "=example"
        self.assertEqual(import_workbook(p, export_workbook(p, m))["sequences"][0]["step_tag"], "=example")


class ProcessValidationTests(unittest.TestCase):
    def test_simultaneous_sequences(self):
        p, m = fixture()
        seq = m["sequences"][0]; second = deepcopy(seq); second["id"] = "SECOND"
        for st in seq["steps"]: st["activations"] = st["activations"][:1]
        for st in second["steps"]: st["activations"] = st["activations"][1:]
        m["sequences"].append(second)
        r = find_route(p, rule()["start"], rule()["end"], "product", m,
                       [{"sequence": "TRANSFER", "step": 10}, {"sequence": "SECOND", "step": 20}])
        self.assertEqual(r["route_count"], 2)

    def test_feedback_never_command_fallback(self):
        p, m = mapped()
        s = snapshot(second=False)
        r = compare_feedback(p, m, s)
        self.assertEqual(r["counts"], {"match": 2})
        self.assertEqual(r["feedback_counts"], {"match": 1, "mismatch": 1})
        del s["tags"]["Demo.V2.Open"]
        self.assertEqual(compare_feedback(p, m, s)["feedback_counts"]["missing_feedback"], 1)
        s["tags"]["Demo.V2.Open"] = True
        self.assertEqual(compare_feedback(p, m, s)["feedback_counts"]["conflicting_feedback"], 1)
        m["feedback_mappings"][0]["states"]["open"] = "Demo.V1.Cmd"
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_matrix(p, m)

    def test_isolation_and_uncertainty(self):
        p, m = fixture(); m["isolation_checks"] = [rule()]
        r = run_isolation(p, m)
        self.assertEqual(r["counts"], {"fail": 1, "pass": 1})
        self.assertIn("LEG2-A", ids(r["results"][0]["route_edges"]))
        m["sequences"][0]["steps"][-1]["activations"][0]["state"] = None
        self.assertEqual(run_isolation(p, m)["counts"], {"fail": 1, "indeterminate": 1})

    def test_differing_service_labels_explicit_chamber(self):
        c = ring_context()
        keep = {"TA100100", "TA100200", "YV100100"}
        for k in ("model", "port_state_model"):
            c[k]["items"] = {i: x for i, x in c[k]["items"].items() if i in keep}
        a = {"item": "TA100100", "port": "P"}; b = {"item": "YV100100", "port": "L"}
        d = {"item": "YV100100", "port": "R"}; e = {"item": "TA100200", "port": "P"}
        c["model"]["conns"] = [{"id": i, "from": x, "to": y, "svc": m, "dir": None} for i, x, y, m in
                                [("PRODUCT", a, b, "product"), ("CLEANING", d, e, "cip")]]
        c["port_state_model"]["verbindingen"] = [{"id": x["id"], "van": x["from"], "naar": x["to"], "medium": x["svc"], "richting": None} for x in c["model"]["conns"]]
        for item, port in (("YV100100", "R"), ("TA100200", "P")):
            next(x for x in c["port_state_model"]["items"][item]["poorten"] if x["naam"] == port)["medium"] = "cip"
        p = create("Fictional cross service valve", [c]); m = empty_matrix(p)
        _, source = fixture()
        m["sequences"] = source["sequences"]
        for st in m["sequences"][0]["steps"]: st["activations"] = st["activations"][:1]
        m["isolation_checks"] = [rule()]
        r = run_isolation(p, m)
        self.assertEqual(r["counts"], {"fail": 1, "pass": 1})
        self.assertEqual(ids(r["results"][0]["route_edges"]), {"PRODUCT", "CLEANING"})

    def test_replay_mismatch_then_unknown_then_match(self):
        p, m = mapped(); h = {"format": "dexpi-tag-history", "schema_version": 1, "frames": []}
        for i, second in enumerate((False, False, True)):
            tags = snapshot(second=second)["tags"]
            if i == 1: del tags["Demo.V2.Closed"]
            h["frames"].append({"timestamp": f"2026-01-01T10:00:0{i}Z", "tags": tags})
        r = run_replay(p, m, h, rule()["start"], rule()["end"], "product")
        self.assertEqual([x["route_status"] for x in r["frames"]], ["mismatch", "indeterminate", "match"])
        self.assertEqual(len(r["frames"][0]["expected_route"]["route_edges"]), 6)
        self.assertEqual(len(r["frames"][0]["feedback_route"]["route_edges"]), 4)

    def test_csv_no_carry_forward_and_monotonic(self):
        _, m = mapped()
        csv = "timestamp,Demo.Step,Demo.V1.Open\n2026-01-01T00:00:00Z,30,1\n2026-01-01T00:00:01Z,30,\n"
        h = parse_csv(m, csv)
        self.assertIs(h["frames"][0]["tags"]["Demo.V1.Open"], True)
        self.assertNotIn("Demo.V1.Open", h["frames"][1]["tags"])
        with self.assertRaisesRegex(ValueError, "increasing"):
            parse_csv(m, csv.replace("00:00:01Z", "00:00:00Z"))

class LocalApiTests(unittest.TestCase):
    def test_workbook_isolation_feedback_and_replay_auth(self):
        import json, re
        from http.client import HTTPConnection
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread
        from dexpi_engineering.project_editor import make_server
        p, m = mapped()
        m["isolation_checks"] = [rule()]
        with TemporaryDirectory() as t, make_server(p, m, Path(t)/"out", 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True); thread.start()
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=20)
            try:
                client.request("GET", "/")
                r = client.getresponse(); self.assertEqual(r.status, 200)
                token = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', r.read().decode()).group(1))["session"]["token"]
                def post(path, data, auth=token):
                    client.request("POST", path, json.dumps(data), {"Content-Type": "application/json", "X-Review-Token": auth})
                    r = client.getresponse()
                    return r.status, json.loads(r.read())
                status, r = post("/workbook-export", m)
                self.assertEqual(status, 200, r)
                w = r["result"]["workbook"]
                self.assertEqual(post("/workbook-import", {"workbook": w}, "wrong")[0], 403)
                status, r = post("/workbook-import", {"workbook": w})
                self.assertEqual(status, 200, r)
                self.assertEqual(r["result"]["matrix"], m)
                self.assertEqual(post("/workbook-import", {"workbook": "invalid"})[0], 400)
                status, r = post("/isolation-checks", m)
                self.assertEqual(status, 200, r)
                self.assertEqual(r["result"]["counts"], {"fail": 1, "pass": 1})
                status, r = post("/feedback-compare", {"matrix": m, "snapshot": snapshot(second=False)})
                self.assertEqual(status, 200, r)
                self.assertEqual(r["result"]["feedback_counts"]["mismatch"], 1)
                h = {"format": "dexpi-tag-history", "schema_version": 1, "frames": [{"timestamp": "2026-01-01T10:00:00Z", "tags": snapshot()["tags"]}]}
                body = {"matrix": m, "history": h, "start": rule()["start"], "end": rule()["end"], "medium": "product"}
                status, r = post("/replay", body)
                self.assertEqual(status, 200, r)
                self.assertEqual(r["result"]["counts"], {"match": 1})
                self.assertFalse((Path(t)/"out").exists(), "Analysis must not write a draft")
            finally:
                client.close(); server.shutdown(); thread.join(timeout=10)
