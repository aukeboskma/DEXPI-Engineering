"""Command line entrypoint; no network, PLC access or overwrite."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
from . import eventlog

from .extract import extract, inventory
from .report import report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dexpi-engineering")
    parser.add_argument("--log-dir",type=Path,help="Local directory for technical and audit logs")
    parser.add_argument("--log-level",choices=eventlog.LEVELS,default="INFO")
    sub = parser.add_subparsers(dest="action", required=True)
    inspect = sub.add_parser("inspect", help="List DXF layers, blocks and attributes")
    inspect.add_argument("drawing", type=Path)
    convert = sub.add_parser("convert", help="Extract a draft model and review report")
    convert.add_argument("drawing", type=Path)
    convert.add_argument("--rules", type=Path, required=True)
    convert.add_argument("--out", type=Path, required=True)
    convert.add_argument("--dexpi-inventory", action="store_true", help="Export unconnected DEXPI 2.0.1 inventory using optional adapter")
    convert.add_argument("--reference", type=Path, help="Compare tagged objects with an existing DEXPI XML")
    bridge = sub.add_parser("bridge", help="Export existing port-level model/shell JSON to draft DEXPI with context")
    bridge.add_argument("drawing", type=Path, help="Original source DXF (identity hash only)")
    bridge.add_argument("--model", type=Path, required=True)
    bridge.add_argument("--shell", type=Path, required=True)
    bridge.add_argument("--context", type=Path, action="append", default=[], help="Optional original context JSON; repeat as needed")
    bridge.add_argument("--geometry", type=Path, help="Optional CAD geometry JSON to create an offline review")
    bridge.add_argument("--out", type=Path, required=True)
    editor = sub.add_parser("editor", help="Generate an offline connection editor")
    editor.add_argument("context_file", type=Path)
    editor.add_argument("--ledger", type=Path, required=True)
    editor.add_argument("--geometry", type=Path)
    editor.add_argument("--out", type=Path, required=True)
    serve = sub.add_parser("serve-editor", help="Run the local editor with automatic DEXPI validation")
    serve.add_argument("context_file", type=Path)
    serve.add_argument("--ledger", type=Path, required=True)
    serve.add_argument("--geometry", type=Path)
    serve.add_argument("--out", type=Path, required=True)
    serve.add_argument("--port", type=int, default=8765)
    for name in ("validate-corrections", "apply-corrections"):
        review = sub.add_parser(name, help="Validate a revision-bound correction proposal")
        review.add_argument("context_file", type=Path)
        review.add_argument("proposal", type=Path)
        if name == "apply-corrections":
            review.add_argument("--out", type=Path, required=True)
    from .project_cli import register, run
    register(sub)
    logs = sub.add_parser("logs",help="Read local structured logs")
    logs.add_argument("--kind",choices=("technical","audit"),default="technical")
    logs.add_argument("--level",choices=eventlog.LEVELS)
    logs.add_argument("--limit",type=int,default=200)
    logs.add_argument("--format",choices=("json","csv"),default="json")
    args = parser.parse_args(argv)
    if args.action=="logs":
        try:
            result=eventlog.read_events(args.kind,args.level,args.limit,path=args.log_dir)
            print(eventlog.as_csv(result) if args.format=="csv" else json.dumps(result,indent=2))
            return 0
        except Exception as exc:
            print(f"Error: {exc}",file=sys.stderr)
            return 1
    try:
        eventlog.configure(args.log_dir,args.log_level)
    except Exception as exc:
        print(f"Error: could not initialize local logs: {exc}",file=sys.stderr)
        return 1
    try:
        started=time.perf_counter()
        eventlog.emit("command_started",action=args.action)
        code=execute(args)
        eventlog.emit("command_completed","ERROR" if code==1 else "WARNING" if code==2 else "INFO",
                      action=args.action,exit_code=code,duration_ms=round((time.perf_counter()-started)*1000,3))
        return code
    finally:
        # Windows cannot remove or rename files while a handler holds them.
        # Release the session on normal exit, exceptions and interruption.
        eventlog.close()


def execute(args):
    from .project_cli import run
    try:
        project_result = run(args)
        if project_result is not None:
            return project_result
        if args.action == "serve-editor":
            from .topology_adapter import read_json
            from .local_editor import serve_editor
            serve_editor(read_json(args.context_file), read_json(args.ledger),
                         read_json(args.geometry) if args.geometry else [], args.out, args.port)
            return 0
        if args.action == "editor":
            from .topology_adapter import read_json
            from .connection_editor import write_editor
            write_editor(args.out, read_json(args.context_file), read_json(args.ledger),
                         read_json(args.geometry) if args.geometry else [])
            return 0
        if args.action in ("validate-corrections", "apply-corrections"):
            from .topology_adapter import read_json
            from .corrections import validate_and_export
            result = validate_and_export(read_json(args.context_file), read_json(args.proposal),
                                         getattr(args, "out", None))
            if args.action=="apply-corrections":
                eventlog.audit("corrections_applied",action=args.action,output_written=True,actions=result.get("actions"))
            print(json.dumps(result, indent=2))
            return 2 if result["findings"] or result["dexpi_validation"] or result["remaining_open_ends"] else 0
        if args.drawing.suffix.lower() != ".dxf" or args.drawing.stat().st_size > 100*1024*1024:
            raise ValueError("Expected a DXF file of at most 100 MiB")
        if args.action == "bridge":
            from .topology_adapter import read_json, export_topology
            if len({p.name for p in args.context}) != len(args.context):
                raise ValueError("Duplicate context filenames")
            context={p.name:read_json(p) for p in args.context}
            source=sha256(args.drawing.read_bytes()).hexdigest()
            model,shell=read_json(args.model),read_json(args.shell)
            geometry=read_json(args.geometry) if args.geometry else None
            ledger=export_topology(model,shell,source,args.out,context)
            if geometry is not None:
                from .topology_review import write_review
                write_review(args.out/"review.html",model,shell,geometry,ledger,context)
            eventlog.audit("draft_bridge_created",action=args.action,output_written=True)
            print(json.dumps({**ledger["summary"],"roundtrip":ledger["roundtrip"],"out":str(args.out)},indent=2))
            return 2 if ledger["findings"] or ledger["excluded"] or ledger["dexpi_validation"] else 0
        if args.action == "inspect":
            print(json.dumps(inventory(args.drawing), indent=2, ensure_ascii=False))
            return 0
        if args.out.exists():
            raise ValueError("Output directory already exists; choose a fresh directory")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        result = extract(args.drawing, args.rules)
        stage = Path(tempfile.mkdtemp(prefix=".pid-", dir=args.out.parent))
        try:
            status = 2 if result["summary"]["blocking_findings"] else 0
            if args.reference:
                try:
                    from .reference import compare_reference
                    result["reference_comparison"] = compare_reference(result, args.reference)
                    comparison = result["reference_comparison"]
                    if comparison["skipped_reference_objects"] or any(row["status"] != "match" for row in comparison["rows"]):
                        status = 2
                except Exception as exc:
                    result["reference_comparison"] = {"error": str(exc)}
                    status = 2
            if args.dexpi_inventory:
                try:
                    from .dexpi import export_inventory
                    issues = export_inventory(result, stage / "draft-inventory.xml")
                    result["dexpi_export"] = {"status": "written", "scope": "inventory_only", "validation_issues": issues}
                except Exception as exc:
                    (stage / "draft-inventory.xml").unlink(missing_ok=True)
                    result["dexpi_export"] = {"status": "refused", "reason": str(exc)}
                    status = 2
            (stage / "draft-model.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            (stage / "review.html").write_text(report(result), encoding="utf-8")
            # mkdir rejects concurrent changes. Never overwrite an existing destination.
            args.out.mkdir(exist_ok=False)
            try:
                for file in stage.iterdir():
                    file.rename(args.out / file.name)
            except Exception:
                # A partial directory remains visible rather than deleting user data.
                raise
            eventlog.audit("draft_conversion_created",action=args.action,output_written=True)
            print(json.dumps({**result["summary"], "dexpi_export": result.get("dexpi_export", "not_requested"), "out": str(args.out)}, indent=2))
            return status
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    except Exception as exc:
        eventlog.emit("command_failed","ERROR",action=args.action,error_type=type(exc).__name__)
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
