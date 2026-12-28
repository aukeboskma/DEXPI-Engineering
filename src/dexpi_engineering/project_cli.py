"""CLI commands for multi-sheet projects, matrices and the local MCP server."""
import json
from pathlib import Path
from . import project, eventlog
from .corrections import digest
from .activation import empty_matrix, validate_matrix
from .routes import find_route


def register(sub):
    p=sub.add_parser("project-import-dxf",help="Import a folder of DXF drawings into a draft project")
    p.add_argument("folder",type=Path);p.add_argument("--rules",type=Path,required=True)
    p.add_argument("--id",required=True);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("project-create",help="Create a draft from one or more process contexts")
    p.add_argument("--id",required=True)
    p.add_argument("contexts",nargs="+",type=Path)
    p.add_argument("--out",required=True,type=Path)
    for name in ("project-add","project-replace"):
        p=sub.add_parser(name,help="Create a new project revision with an added or replaced drawing")
        p.add_argument("project",type=Path);p.add_argument("context",type=Path)
        p.add_argument("--out",type=Path,required=True)
    for name in ("project-validate","project-candidates"):
        p=sub.add_parser(name,help="Review project integrity or find off-page link candidates")
        p.add_argument("project",type=Path)
    p=sub.add_parser("project-diff",help="Compare two draft project revisions")
    p.add_argument("project",type=Path);p.add_argument("new_project",type=Path)
    p=sub.add_parser("matrix-compare-snapshot",help="Compare expected command bits with an offline tag snapshot")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path);p.add_argument("snapshot",type=Path)
    p=sub.add_parser("matrix-export-xlsx",help="Export a revision-bound activation workbook")
    p.add_argument("project",type=Path);p.add_argument("--matrix",type=Path);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("matrix-import-xlsx",help="Import a reviewed activation workbook into a new draft")
    p.add_argument("project",type=Path);p.add_argument("workbook",type=Path);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("matrix-check-isolation",help="Check explicitly forbidden process connections")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path)
    p=sub.add_parser("matrix-compare-feedback",help="Compare offline command and independent feedback tags")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path);p.add_argument("snapshot",type=Path)
    p=sub.add_parser("matrix-replay",help="Replay timestamped JSON or CSV tag samples offline")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path);p.add_argument("history",type=Path)
    p.add_argument("--medium",required=True)
    p.add_argument("--start",nargs=3,metavar=("SHEET","ITEM","PORT"),required=True)
    p.add_argument("--end",nargs=3,metavar=("SHEET","ITEM","PORT"),required=True)
    p.add_argument("--out",type=Path)
    p=sub.add_parser("matrix-rebind",help="Explicitly migrate a matrix if all referenced drawings are unchanged")
    p.add_argument("project",type=Path);p.add_argument("new_project",type=Path);p.add_argument("matrix",type=Path)
    p.add_argument("--reason",required=True);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("project-export",help="Export combined DEXPI with reviewed numbered off-page references")
    p.add_argument("project",type=Path);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("project-apply",help="Apply a revision-bound link proposal to a fresh project")
    p.add_argument("project",type=Path);p.add_argument("proposal",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("matrix-create",help="Create an empty revision-bound activation matrix")
    p.add_argument("project",type=Path);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("matrix-check-routes",help="Run reviewed named-leg route checks for matrix steps")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path)
    p=sub.add_parser("matrix-validate",help="Validate activation rows and state mappings")
    p.add_argument("project",type=Path);p.add_argument("matrix",type=Path)
    p=sub.add_parser("project-route",help="Trace a structural or expected step route between explicit ports")
    p.add_argument("project",type=Path);p.add_argument("--medium",required=True)
    p.add_argument("--start",nargs=3,metavar=("SHEET","ITEM","PORT"),required=True)
    p.add_argument("--end",nargs=3,metavar=("SHEET","ITEM","PORT"),required=True)
    p.add_argument("--matrix",type=Path);p.add_argument("--step",nargs=2,action="append",default=[],metavar=("SEQUENCE","NUMBER"))
    p=sub.add_parser("project-editor",help="Generate an offline multi-drawing or matrix editor")
    p.add_argument("project",type=Path);p.add_argument("--matrix",type=Path);p.add_argument("--out",type=Path,required=True)
    p=sub.add_parser("serve-project",help="Serve the local project editor and route simulator")
    p.add_argument("project",type=Path);p.add_argument("--matrix",type=Path)
    p.add_argument("--out",type=Path,required=True,help="Fresh directory for reviewed project or matrix output")
    p.add_argument("--port",type=int,default=8766)
    p=sub.add_parser("mcp",help="Start a read-only local stdio MCP server")
    p.add_argument("project",type=Path);p.add_argument("--matrix",type=Path)


def run(args):
    action=args.action
    if action=="project-import-dxf":
        from .dxf_import import import_folder
        result=import_folder(args.folder,args.rules,args.out,args.id)
        print(json.dumps({k:v for k,v in result.items() if k not in ("files","project_summary")},indent=2))
        return 2 if result["failed"] else 0
    if action=="project-create":
        p=project.create(args.id,[project.read(x) for x in args.contexts])
        project.write(args.out,p)
        eventlog.audit("project_created",action=action,result_sha256=digest(p),revision=p["revision"],output_written=True)
        print(json.dumps(project.validate(p),indent=2));return 0
    if not action.startswith(("project-","matrix-")) and action not in ("serve-project","mcp"):
        return None
    p=project.read(args.project)
    if action in ("project-add","project-replace"):
        r=project.add_sheet(p,project.read(args.context),replace=action=="project-replace")
        project.write(args.out,r);eventlog.audit("project_revision_saved",action=action,base_sha256=digest(p),result_sha256=digest(r),revision=r["revision"],output_written=True);data=project.validate(r)
    elif action=="project-validate":
        data=project.validate(p)
    elif action=="project-candidates":
        data=project.candidates(p)
    elif action=="project-diff":
        from .revisions import compare
        data=compare(p,project.read(args.new_project))
    elif action=="matrix-compare-snapshot":
        from .observations import compare_snapshot
        data=compare_snapshot(p,project.read(args.matrix),project.read(args.snapshot))
    elif action=="matrix-export-xlsx":
        from .workbook import export_workbook
        data=export_workbook(p,project.read(args.matrix) if args.matrix else None)
        with args.out.open("xb") as f: f.write(data)
        eventlog.audit("workbook_exported",action=action,base_sha256=digest(p),output_written=True);return 0
    elif action=="matrix-import-xlsx":
        from .workbook import import_workbook, MAX_BYTES
        if args.workbook.stat().st_size>MAX_BYTES: raise ValueError("Workbook exceeds 2 MiB")
        data=import_workbook(p,args.workbook.read_bytes())
        project.write(args.out,data)
        eventlog.audit("workbook_imported",action=action,base_sha256=digest(p),result_sha256=digest(data),output_written=True);data=validate_matrix(p,data)
    elif action=="matrix-check-isolation":
        from .isolation import run_isolation
        data=run_isolation(p,project.read(args.matrix))
    elif action=="matrix-compare-feedback":
        from .feedback import compare_feedback
        data=compare_feedback(p,project.read(args.matrix),project.read(args.snapshot))
    elif action=="matrix-replay":
        from .replay import run_replay, parse_csv, MAX_BYTES
        m=project.read(args.matrix)
        if args.history.stat().st_size>MAX_BYTES: raise ValueError("History exceeds 2 MiB")
        h=parse_csv(m,args.history.read_text(encoding="utf-8-sig")) if args.history.suffix.lower()==".csv" else project.read(args.history)
        data=run_replay(p,m,h,project.endpoint(*args.start),project.endpoint(*args.end),args.medium)
        if args.out:
            project.write(args.out,data)
            eventlog.audit("replay_report_saved",action=action,base_sha256=digest(p),output_written=True)
    elif action=="matrix-rebind":
        from .revisions import rebind_matrix
        data=rebind_matrix(p,project.read(args.new_project),project.read(args.matrix),args.reason)
        project.write(args.out,data)
        eventlog.audit("matrix_rebound",action=action,base_sha256=digest(p),result_sha256=digest(data),output_written=True)
        return 0
    elif action=="project-export":
        from .project_export import export_project
        data=export_project(p,args.out)
        eventlog.audit("project_exported",action=action,base_sha256=digest(p),output_written=True)
    elif action=="project-apply":
        r=project.apply_links(p,project.read(args.proposal));project.write(args.out,r);eventlog.audit("project_revision_saved",action=action,base_sha256=digest(p),result_sha256=digest(r),revision=r["revision"],output_written=True);data=project.validate(r)
    elif action=="matrix-create":
        m=empty_matrix(p);project.write(args.out,m);eventlog.audit("matrix_created",action=action,base_sha256=digest(p),result_sha256=digest(m),output_written=True);return 0
    elif action=="matrix-check-routes":
        from .route_checks import run_checks
        data=run_checks(p,project.read(args.matrix))
    elif action=="matrix-validate":
        data=validate_matrix(p,project.read(args.matrix))
    elif action=="project-route":
        selections=[{"sequence":s,"step":int(n)} for s,n in args.step]
        data=find_route(p,project.endpoint(*args.start),project.endpoint(*args.end),args.medium,
                        project.read(args.matrix) if args.matrix else None,selections)
    elif action=="project-editor":
        from .project_editor import write_editor
        write_editor(args.out,p,project.read(args.matrix) if args.matrix else None);return 0
    elif action=="serve-project":
        from .project_editor import serve
        serve(p,project.read(args.matrix) if args.matrix else None,args.out,args.port);return 0
    elif action=="mcp":
        from .mcp_server import run_server
        run_server(p,project.read(args.matrix) if args.matrix else None);return 0
    else:
        raise ValueError("Unsupported project command")
    print(json.dumps(data,ensure_ascii=False,indent=2))
    return 2 if isinstance(data,dict) and (data.get("findings") or data.get("excluded") or data.get("dexpi_validation") or data.get("project_validation",{}).get("findings") or data.get("found") is False or any(k not in ("match","pass") for k in data.get("counts",{})) or any(k!="match" for k in data.get("feedback_counts",{})) or any(k!="match" for k in data.get("command_counts",{}))) else 0
