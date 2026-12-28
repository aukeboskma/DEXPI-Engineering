"""Generate a fictional mixed-service ring and a timestamped history."""
import csv
import json
import sys
from copy import deepcopy
from pathlib import Path
from dexpi_engineering.project import create, endpoint, read, write
from dexpi_engineering.activation import empty_matrix, validate_matrix

out = Path(sys.argv[1])
out.mkdir(exist_ok=False, parents=True)
here = Path(__file__).resolve().parent
base = read(here.parent / "parallel-routes" / "project.json")
ring = deepcopy(base["sheets"]["RING"]["context"])
model, shell = ring["model"], ring["port_state_model"]


def item(i, kind, ports, box, states=None):
    model["items"][i] = {"cat": "component" if states else "equipment", "kind": kind, "tag": i, "bb": box}
    shell["items"][i] = {"poorten": [{"naam": n, "medium": m, "xy": xy} for n, m, xy in ports], "standen": states or {}}


def edge(i, a, b, medium, geometry):
    model["conns"].append({"id": i, "from": a, "to": b, "svc": medium, "dir": None, "geom": geometry})
    shell["verbindingen"].append({"id": i, "van": a, "naar": b, "medium": medium, "richting": None})


# Move the original side branch to the top left of the ring and add a separate
# cleaning supply. The isolation valve has an explicit cross-service chamber.
# All identifiers are fictional.
for name, box in {"TA100100": [-8,-6,0,6], "TA100200": [100,-6,108,6],
                  "TA100300": [15,40,25,48], "YV100100": [35,17,65,23], "YV100200": [35,-23,65,-17]}.items():
    model["items"][name]["bb"] = box
item("CIP_SOURCE", "tank", [("P","cip",[0,-45])], [-12,-51,0,-39])
item("CIP_ISOLATION", "on_off_valve", [("L","cip",[10,-45]),("R","product",[30,-45])],
     [10,-48,30,-42], {"open":[["L","R"]],"closed":[]})
edge("CIP-FEED", {"item":"CIP_SOURCE","port":"P"}, {"item":"CIP_ISOLATION","port":"L"}, "cip", [[0,-45],[10,-45]])
edge("CIP-TO-RING", {"item":"CIP_ISOLATION","port":"R"}, {"item":"J:RING:1","port":None}, "product", [[30,-45],[30,-34],[20,-34],[20,0]])
project = create("Fictional product ring and CIP supply", [ring])
matrix = empty_matrix(project)
original = read(here.parent / "parallel-routes" / "matrix.json")
transfer = deepcopy(original["sequences"][0]); transfer["step_tag"] = "Demo.Transfer.Step"
for st in transfer["steps"]:
    for n, a in enumerate(st["activations"], 1):
        a["command_tag"] = f"Demo.Leg{n}.Cmd"
matrix["sequences"] = [transfer, {"id":"CLEANING","name":"Cleaning supply","step_tag":"Demo.Cleaning.Step",
    "steps":[{"number":n,"name":label,"activations":[{"sheet":"RING","item":"CIP_ISOLATION","active":state=="open","state":state,"command_tag":"Demo.CIP.Cmd"}]}
             for n,label,state in ((0,"Isolated","closed"),(10,"Connected","open"))]}]
matrix["feedback_mappings"] = [{"sheet":"RING","item":item,"states":{"open":f"Demo.{tag}.Open","closed":f"Demo.{tag}.Closed"}}
    for item,tag in (("YV100100","Leg1"),("YV100200","Leg2"),("CIP_ISOLATION","CIP"))]
matrix["route_checks"] = deepcopy(original["route_checks"])
for check in matrix["route_checks"]:
    for case in check["cases"]:
        case["selected_steps"].append({"sequence":"CLEANING","step":0})
matrix["isolation_checks"] = [{"id":"PRODUCT-CIP","name":"Product and CIP supplies must remain separated",
    "start":endpoint("RING","TA100100","P"),"end":endpoint("RING","CIP_SOURCE","P"),
    "cases":[{"id":"isolated","selected_steps":[{"sequence":"TRANSFER","step":30},{"sequence":"CLEANING","step":0}]},
             {"id":"intentional-conflict","selected_steps":[{"sequence":"TRANSFER","step":30},{"sequence":"CLEANING","step":10}]}]}]
validate_matrix(project,matrix)
write(out/"project.json",project);write(out/"matrix.json",matrix)
fields = ["timestamp","Demo.Transfer.Step","Demo.Cleaning.Step","Demo.Leg1.Cmd","Demo.Leg2.Cmd","Demo.CIP.Cmd",
          "Demo.Leg1.Open","Demo.Leg1.Closed","Demo.Leg2.Open","Demo.Leg2.Closed","Demo.CIP.Open","Demo.CIP.Closed"]
with (out/"history.csv").open("x",encoding="utf-8",newline="") as f:
    w=csv.writer(f);w.writerow(fields)
    for i, second in enumerate((True, False, None, True)):
        w.writerow([f"2026-01-01T10:00:0{i}Z",30,0,1,1,0,1,0,
                    "" if second is None else int(second),"" if second is None else int(not second),0,1])
print(out)
