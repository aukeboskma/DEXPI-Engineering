"""Compare a user-supplied tag snapshot with explicit expected command assignments.

The snapshot is inert input, not a PLC connector. A command bit does not prove a
valve's actual position, equipment feedback, product flow or process safety.
"""
from .activation import validate_matrix, selections

FORMAT="dexpi-tag-snapshot"


def compare_snapshot(project,matrix,snapshot):
    validate_matrix(project,matrix)
    if snapshot.get("format")!=FORMAT or snapshot.get("schema_version")!=1 or not isinstance(snapshot.get("tags"),dict):
        raise ValueError("Expected a version 1 tag snapshot")
    tags=snapshot["tags"]
    if any(not isinstance(k,str) or not k.strip() for k in tags):
        raise ValueError("Invalid snapshot tag identity")
    selected=[]
    findings=[]
    rows=[]
    for sequence in matrix["sequences"]:
        tag=sequence.get("step_tag")
        sid=sequence["id"]
        if not tag or tag not in tags:
            findings.append({"code":"missing_step_tag","sequence":sid,"tag":tag})
            continue
        value=tags[tag]
        step=next((x for x in sequence["steps"] if type(value) is int and x["number"]==value),None)
        if step is None:
            findings.append({"code":"unknown_step_value","sequence":sid,"tag":tag})
            continue
        selected.append({"sequence":sid,"step":step["number"]})
        for a in step["activations"]:
            command=a.get("command_tag")
            row={"sequence":sid,"step":step["number"],"sheet":a["sheet"],"item":a["item"],
                 "command_tag":command,"expected_active":a["active"],"expected_port_state":a.get("state")}
            if a.get("condition"):
                row["status"]="conditional_not_evaluated"
            elif not command or command not in tags:
                row["status"]="missing_command_tag"
            elif type(tags[command]) is not bool:
                row["status"]="invalid_command_type"
            else:
                row["observed_command"]=tags[command]
                row["status"]="match" if tags[command]==a["active"] else "mismatch"
            rows.append(row)
    # Reject conflicting simultaneous expectations, not merely report a green match.
    selections(project,matrix,selected)
    counts={}
    for row in rows:
        counts[row["status"]]=counts.get(row["status"],0)+1
    return {"status":"draft","selected_steps":selected,"findings":findings,"assignments":rows,"counts":counts,
            "limitations":"Offline command-bit comparison only. No live PLC access, actual equipment position or flow verification."}
