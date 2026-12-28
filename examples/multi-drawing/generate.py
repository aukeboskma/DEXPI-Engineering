"""Generate fictional project revisions, matrix, route and native DEXPI demo."""
from argparse import ArgumentParser
from pathlib import Path
from dexpi_engineering.project import create, read, write, candidates, apply_links, PATCH_FORMAT, endpoint
from dexpi_engineering.activation import empty_matrix
from dexpi_engineering.corrections import digest
from dexpi_engineering.routes import find_route
from dexpi_engineering.project_editor import write_editor
from dexpi_engineering.project_export import export_project

p=ArgumentParser()
p.add_argument("out",type=Path)
args=p.parse_args()
args.out.mkdir(parents=True,exist_ok=False)
here=Path(__file__).parent
unlinked=create("Fictional transfer",[read(here/"sheet-a.json"),read(here/"sheet-b.json")])
write(args.out/"unlinked-project.json",unlinked)
write_editor(args.out/"connection-review.html",unlinked)
match=candidates(unlinked)[0]
proposal={"format":PATCH_FORMAT,"schema_version":1,"base_sha256":digest(unlinked),
          "actions":[{"kind":"connect","id":"DEMO-LINK","out":match["out"],"in":match["in"],"note":"Fictional demonstration: verified matching labels."}]}
write(args.out/"link-proposal.json",proposal)
linked=apply_links(unlinked,proposal)
write(args.out/"project.json",linked)
matrix=empty_matrix(linked)
matrix["sequences"]=[{"id":"TRANSFER","name":"Fictional transfer sequence","step_tag":"Demo.Step",
    "steps":[{"number":10,"name":"Idle","activations":[{"sheet":"A","item":"VALVE","active":False,"state":"closed"}]},
             {"number":20,"name":"Transfer","activations":[{"sheet":"A","item":"VALVE","active":True,"state":"open"}]}]}]
write(args.out/"matrix.json",matrix)
write_editor(args.out/"project-workspace.html",linked,matrix)
write(args.out/"route.json",find_route(linked,endpoint("A","SOURCE","P"),endpoint("B","DESTINATION","P"),"product",matrix,[{"sequence":"TRANSFER","step":20}]))
export_project(linked,args.out/"dexpi")
print("Fictional demo created:",args.out)
