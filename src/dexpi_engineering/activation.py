"""Explicit sequence activation matrices; no PLC access or inferred state."""
from collections import defaultdict
from copy import deepcopy

from .corrections import digest
from .project import validate, text

FORMAT = "dexpi-activation-matrix"


def validate_matrix(project, matrix):
    validate(project)
    if (matrix.get("format")!=FORMAT or matrix.get("schema_version")!=1 or
            matrix.get("project_sha256")!=digest(project) or not isinstance(matrix.get("sequences"),list)):
        raise ValueError("Activation matrix does not match project revision")
    sequences=set()
    for seq in matrix["sequences"]:
        sid=text(seq["id"],"sequence ID")
        text(seq["name"],"sequence name")
        if sid in sequences:
            raise ValueError("Duplicate sequence ID")
        sequences.add(sid)
        # An external tag mapping is an opaque string. It is never executed.
        if seq.get("step_tag") is not None:
            text(seq["step_tag"],"external step tag")
        if not isinstance(seq["steps"],list) or not seq["steps"]:
            raise ValueError("Sequence needs at least one step")
        numbers=set()
        for step in seq["steps"]:
            n=step["number"]
            if type(n) is not int or n in numbers:
                raise ValueError("Invalid or duplicate step number")
            numbers.add(n)
            text(step["name"],"step name")
            if not isinstance(step["activations"],list):
                raise ValueError("Expected activation list")
            seen=set()
            for a in step["activations"]:
                k=(a["sheet"],a["item"])
                if k in seen:
                    raise ValueError("An object has conflicting activation rows in a step")
                seen.add(k)
                try:
                    spec=project["sheets"][k[0]]["context"]["port_state_model"]["items"][k[1]]
                except KeyError as exc:
                    raise ValueError("Unknown activation object") from exc
                if type(a["active"]) is not bool:
                    raise ValueError("Activation must explicitly be true or false")
                state=a.get("state")
                if state is not None and state not in spec.get("standen",{}):
                    raise ValueError(f"Unknown port state for {k}: {state}")
                if a.get("condition") is not None:
                    text(a["condition"],"condition",4000)
                if a.get("command_tag") is not None:
                    text(a["command_tag"],"external command tag")
    from .feedback import validate_feedback
    validate_feedback(project,matrix)
    from .route_checks import validate_specs
    validate_specs(project,matrix)
    from .isolation import validate_isolation
    validate_isolation(project,matrix)
    return {"status":"draft","route_checks":len(matrix.get("route_checks",[])),"isolation_checks":len(matrix.get("isolation_checks",[])),
            "feedback_mappings":len(matrix.get("feedback_mappings",[])),"sequences":len(sequences),"steps":sum(len(s["steps"]) for s in matrix["sequences"])}


def selections(project, matrix, selected):
    """Combine step selections. Unknown/conditional state never opens a path."""
    validate_matrix(project,matrix)
    active={}
    used=set()
    warnings=[]
    for choice in selected:
        sid,n=choice["sequence"],choice["step"]
        if sid in used:
            raise ValueError("Only one step per sequence may be selected")
        used.add(sid)
        seq=next((s for s in matrix["sequences"] if s["id"]==sid),None)
        step=next((s for s in seq["steps"] if s["number"]==n),None) if seq else None
        if not step or type(n) is not int:
            raise ValueError("Unknown sequence or step")
        for a in step["activations"]:
            k=(a["sheet"],a["item"])
            value={"active":a["active"],"state":a.get("state"),"conditional":bool(a.get("condition"))}
            if k in active and active[k]!=value:
                raise ValueError(f"Conflicting simultaneous step states for {k}")
            active[k]=value
            if value["conditional"]:
                warnings.append({"code":"conditional_activation_not_evaluated","sheet":k[0],"item":k[1]})
    return active,warnings


def empty_matrix(project):
    validate(project)
    return {"format":FORMAT,"schema_version":1,"project_sha256":digest(project),"sequences":[]}
