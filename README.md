# DEXPI Engineering — 0.9.0-beta.2

A standalone, offline DXF-to-DEXPI engineering toolkit. Extract tagged assets, inspect source geometry, bridge an existing port-level model to DEXPI 2.0.1, review missing connections in a browser, connect drawings into a revisioned project, define activation matrices, trace expected routes, and expose read-only context through MCP.

**All output is draft engineering data.** The toolkit does not approve topology, establish process safety, operate equipment or write to controllers. The XML represents physical topology, not a DEXPI diagram or a ready-to-use SCADA screen.

## Installation

Python 3.12 or newer is required. Install the optional DEXPI dependencies for topology export and correction validation.

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[dexpi]"
.\.venv\Scripts\dexpi-engineering.exe --help
```

Linux:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install '.[dexpi]'
.venv/bin/dexpi-engineering --help
```

Activate the virtual environment or use its executable for the commands below. Installation needs internet access; normal operation is offline.

## Import a DXF folder into one project

In the Windows launcher use **Import DXF folder…**. Select the input folder
and output parent, enter a project ID, and scan the folder. The scan includes
top-level `.dxf` files (case-insensitive); subfolders are not scanned. Select
a representative drawing and click **Drawing details** to inspect actual block
names, attribute keys and layers. Load or edit recognition rules and explicitly
confirm them before running the batch. The built-in rules are fictional examples,
not a universal CAD standard.

- `pipe_layers` assigns a network medium to each recognized pipe layer;
  `snap_tolerance` is in drawing units.
- `blocks` maps block names to DEXPI classes and named local port coordinates.
  Optional `port_media` sets the medium per port; unconnected ports without
  an explicit medium remain unknown. No equipment internal paths are assumed.
- For off-page references use `FlowInPipeOffPageConnector` or
  `FlowOutPipeOffPageConnector`, exactly one port, a `code_attribute` and an
  optional `drawing_attribute` containing the target sheet ID (DXF filename stem).
  The import does not infer connector direction from arrows or matching text.

**Import folder** runs in the background. Each file has an independent outcome
and a local progress checkpoint. A corrupt file does not discard other results.
The output contains the rules used, per-file extraction and context JSON,
standalone drawing-review HTML, `import-report.json` and a combined
`project.json` when at least one drawing was imported. Failed or unrecognized
files are reported; explicitly confirm before opening a partial project.
Re-run with corrected rules in a fresh output directory to retry; existing
outputs and original DXFs are never overwritten.

Select **Open project**, then **Start workspace**. The project connection tab
offers a sheet selector, red unresolved pipe ends, historical import findings and
compatible off-page candidates. Review and propose cross-sheet links explicitly.
For within-sheet corrections choose a drawing and **Review open ends**; export
the revision-bound proposal from the single-drawing editor, then use
**Apply sheet proposal…** in the project workspace. Strict native DEXPI validation
must pass before a new project revision is saved. Reopen that revision; disconnect
affected cross-sheet links before replacing a linked sheet. Existing activation
matrices must be reviewed against the new project revision.

The drawing view shows a reconstructed schematic of recognized geometry, not
a full CAD rendering. Ambiguous intersections, unsupported drawing entities and
missing recognition rules remain findings. Inspect real drawings before using any
routes. The 42-sheet fictional regression fixture checks batch and connector
behavior, not performance or recognition accuracy on actual plant drawings.

CLI equivalent:

```powershell
.\DEXPI-Engineering.exe project-import-dxf "C:\Drawings" --rules rules.json --id "Plant draft" --out "C:\Reviews\import-001"
```

Exit code 2 reports failed drawings in the batch; inspect the import report.
All files remain local.

## 1. Extract from DXF

```bash
dexpi-engineering inspect examples/demo.dxf
dexpi-engineering convert examples/demo.dxf --rules examples/rules.json --out demo-result --dexpi-inventory
```

Start by inspecting CAD layers, block names and attributes. Configure recognition rules using `examples/rules.json` as a fictional example. Distances and tolerances use drawing units. The converter recognises configured objects, ports and candidate links; it does not determine arbitrary CAD semantics. The inventory XML intentionally contains no inferred pipe connectivity. Use `--reference reference.xml` to compare recognised tagged assets against a reference inventory.

## 2. Bridge a port-level model

For an existing extraction pipeline producing the supported `model.json` and `shell.json` (the latter may also be named `schil.json`):

```bash
dexpi-engineering bridge drawing.dxf --model model.json --shell shell.json --geometry geom.json --out bridge-result
```

Optional `--context file.json` arguments preserve additional source context, including PLC step definitions, symbolic transfers and drawings. Use files from the same source revision. The DXF is hashed for identity, but the original extraction cannot be independently verified.

Outputs:

- `draft-topology.xml`: inventory, ports, junctions and physical piping, one segment per structural connection. Unknown endpoints stay open; no flow direction is inferred from endpoint order.
- `process-context.json`: original model, port-state model and supplied context. Signals remain in this sidecar.
- `translation-ledger.json`: original-to-DEXPI IDs, endpoint mapping, exclusions, warnings and strict XML round-trip results.
- `review.html`: offline read-only overlay if geometry was provided.

## 3. Review missing connections visually

Try the [fictional connection-review demo](examples/connection-review/README.md) before using your own drawing.

```bash
dexpi-engineering editor bridge-result/process-context.json --ledger bridge-result/translation-ledger.json --geometry geom.json --out connection-editor.html
```

Open the file in a modern browser. No server, internet connection or credentials are required.

For automatic strict DEXPI validation and direct application from the same interface, run the loopback-only local editor instead:

```bash
dexpi-engineering serve-editor bridge-result/process-context.json --ledger bridge-result/translation-ledger.json --geometry geom.json --out corrected-result
```

Open `http://127.0.0.1:8765/` (use `--port` to change it). Every changed action list triggers the strict validator, and **Apply to new draft** is enabled only after validation succeeds. The destination is fixed when starting the server; restart with a fresh destination and revised context for the next revision. The server binds to loopback only, rejects unauthorised POSTs and serves no arbitrary files. Keep it on your own engineering workstation.

1. Select an open end in the list or on the drawing. The editor centres the drawing on it.
2. Select a free compatible named port, another compatible open end, or an interior point on an existing physical pipe. Nearby candidates are ranked only by distance. They are **not** proven connections.
3. Optionally add route waypoints. Enter the engineering reason and add the proposal. Alternatively record an intentionally open end with a reason.
4. Review the green dashed routes, undo if necessary, and export `connection-proposal.json`. To resume, open the same editor and import the file. The editor does not save to the original drawing.
5. The translation findings panel separates other mapping problems from actual source open ends. Shared ports, unclassified equipment and unknown connector types require separate source-model corrections.

The editor does basic consistency checks immediately. A proposal is revision-bound using SHA-256 over the entire input context. A proposal cannot be replayed against a different revision or silently overwrite the original.

## 4. Validate and apply corrections

```bash
dexpi-engineering validate-corrections bridge-result/process-context.json connection-proposal.json
dexpi-engineering apply-corrections bridge-result/process-context.json connection-proposal.json --out corrected-result
```

Both commands verify model/shell consistency, compatible media, free named ports, conflicting edits, source revision and geometric orientation. They export and strictly reload XML and verify object identity, port identity and physical endpoint references. Mandatory DEXPI rule errors and newly introduced unmapped or shared physical endpoints block output. The original model is unchanged. The apply command creates a new directory containing updated model, shell, context, XML, ledger, proposal and `review-validation.json` (before/after metrics, remaining open ends, findings and round-trip results).

Use the revised context and ledger to generate a fresh editor for the next revision. Connecting an open end to a physical pipe splits that pipe at the chosen point; the first segment retains its existing ID. Connecting two open ends creates an explicit junction. A modified connection's flow direction becomes unknown. Existing equipment, port names and PLC context are preserved; affected PLC paths must be reviewed again.

### Limitations

- A connection is not process approval. Human verification is required even if all validation checks pass.
- Geometry must contain at least one independently matching endpoint anchor (within 1.5 drawing units); conflicting or ambiguous orientation is read-only. Signal branches and self-loops are unsupported. Signals remain sidecar-only.
- One geometry edit or split per existing edge per revision; apply and regenerate the editor for subsequent changes. Translation-only problems cannot be fixed by fabricating physical links.
- The initial DXF rule engine and the existing model bridge have different input schemas. Arbitrary CAD drawings cannot automatically become the port-level input of the connection editor.
- Original CAD provenance records are retained; changed physical geometry lives in the revised connection model. Review existing paths, process passages, line metadata and PLC context after topology changes.
- No DEXPI diagram representation, plant commissioning validation or controller integration is included.

Exit codes: 0 = success without findings; 1 = error/refusal; 2 = usable draft or successful validation with unresolved findings. An exit code of 2 does not mean mandatory XML validation failed.

## 5. Multi-drawing projects

![Multi-drawing process model illustration](docs/images/multi-drawing-project.png)

Each drawing remains an independent, hash-verified context. Object identities are scoped by sheet, so equal tags do not merge equipment automatically. Review connector pairs explicitly; exact code matches are only suggestions. Opposite directions, identical media and one link per connector are required.

Try the [fictional multi-drawing demo](examples/multi-drawing/README.md):

```bash
python examples/multi-drawing/generate.py multi-drawing-demo
dexpi-engineering serve-project multi-drawing-demo/project.json --matrix multi-drawing-demo/matrix.json --out demo-reviewed
```

Open `http://127.0.0.1:8766/`. The workspace contains connection review, activation matrix, route viewer with expected route and forbidden-connection checks, independent feedback/history replay, and system logs. The drawings show source connection geometry and named port markers (not a native DEXPI graphic or a full CAD rendering).

To create a project from your own previously bridged contexts:

```bash
dexpi-engineering project-create --id MyProject sheet-a/process-context.json sheet-b/process-context.json --out project.json
dexpi-engineering project-candidates project.json
dexpi-engineering project-editor project.json --out project-review.html
dexpi-engineering project-apply project.json project-link-proposal.json --out project-revision-2.json
dexpi-engineering project-validate project-revision-2.json
dexpi-engineering project-export project-revision-2.json --out combined-dexpi
```

The offline editor exports a revision-bound link proposal; the local server automatically validates each changed proposal and can apply it directly into a fresh output directory. Saved project and matrix filenames identify the respective bound revision. Review reasons are mandatory. All outputs remain drafts. The combined XML contains both conceptual models and native `PipeOffPageConnectorReferenceByNumber` references (when reviewed connector numbers are unique on the destination drawing). Strict reload checks objects, ports, pipe endpoints and both connector-reference records. The project JSON preserves the individual drawing revisions and review provenance. Duplicate normalized tags or ambiguous connector numbers block combined XML export rather than merging assets or guessing references.

Use `project-add` to append another context. To replace a sheet, first disconnect affected reviewed links in a new revision, then use `project-replace` with that sheet's revised context. Keep earlier revision files for audit. Use `project-diff old.json new.json` to compare changed drawing objects, port-state definitions, connections and links. Validate and re-review the new connectors. Project integrity validation is structural; combined XML validation is performed by `project-export`, not by connector matching alone.

## 6. Activation matrices and expected routes

![Activation matrix and expected process route illustration](docs/images/activation-matrix-route.png)

An activation matrix is bound to the exact project digest. It contains sequences, integer step numbers, expected active/inactive assignments, explicit source-model port states, optional conditions, and optional external step or command tag labels. A tag is metadata, not executable PLC code. Missing state is unknown, not assumed closed or open. The browser matrix editor lets engineers assign states at the intersection of an object and step.

The route engine uses reviewed inter-sheet links, explicit pipes, unconditional port groups and selected step-state port groups. It does not infer a valve state from an active bit. Conditional paths are excluded until explicitly resolved; opaque conditions and one-way port-group semantics are not evaluated. For simultaneous steps, contradictory assignments are rejected. Shared ports and mixed-media junctions block traversal. The result includes the exact union of all simple source-to-destination routes, including parallel legs and ring sections. The legacy shortest path is also returned for compatibility. It is not proof of actual flow, direction, capacity, sterility or safety.

```bash
dexpi-engineering matrix-create project-revision-2.json --out matrix.json
dexpi-engineering matrix-validate project-revision-2.json matrix.json
dexpi-engineering project-route multi-drawing-demo/project.json --medium product --start A SOURCE P --end B DESTINATION P --matrix multi-drawing-demo/matrix.json --step TRANSFER 20
```

Repeat `--step SEQUENCE NUMBER` for multiple sequences. In the browser, select multiple steps (one per sequence) in the route and case multi-selects. No selection means structural-only tracing. Active objects are marked blue. A changed project requires a matrix reviewed against the new digest; the tool deliberately does not silently rebind it. Use `matrix-rebind old-project.json new-project.json old-matrix.json --reason "Reviewed unchanged drawings" --out revised-matrix.json` only when every referenced drawing hash is unchanged. The new copy records the migration and flags routes for re-review. If a referenced drawing changed, manual matrix review is required.

### Parallel legs, rings and expected route checks

![Fictional parallel legs and ring analysis](docs/images/parallel-route-check.png)

The route engine computes **exact physical edge coverage** by decomposing the undirected connectivity graph into biconnected blocks. This avoids treating a loop attached at only one junction as a valid alternative destination route. Distinct parallel pipes are retained, and internal multi-port chambers are represented as groups rather than false independent routes. Green highlights show all available routes; orange dashed lines show traversable edges reachable from the source but outside every simple destination route. They are not necessarily dead ends or flowing pipes. The individual route list is bounded (32 by default); its truncation does **not** truncate the exact coverage. Cycle rank counts independent cycles, not named physical rings. Directional flow is not inferred.

Try the [fictional parallel-route demo](examples/parallel-routes/README.md):

```bash
dexpi-engineering --log-dir demo-logs serve-project examples/parallel-routes/project.json --matrix examples/parallel-routes/matrix.json --out demo-ring-review
dexpi-engineering --log-dir demo-logs matrix-check-routes examples/parallel-routes/project.json examples/parallel-routes/matrix.json
```

In the route viewer, select a source, destination and medium, then choose a step. Both open legs are highlighted together; the route selector can isolate an individually enumerated variant. Expected-route checks are stored in the activation matrix and explicitly authored in the same workspace: create a check for the chosen ports, select common edges, assign exclusive edges to named legs, then add a case selecting a step and the expected legs (none means blocked). The browser can capture the last traced coverage as a *selection* for manual review; it never declares that coverage correct automatically.

The checker compares the exact physical pipe/off-page edge sets rather than the number of paths. Unexpected edges fail; missing edges fail if states are known. With unknown, conditional or unresolved one-way state definitions, the check is indeterminate unless an unexpected connected edge already proves a mismatch. This is intentionally conservative: unknown state warnings can relate to other components on the same medium. A pass establishes only matching expected connectivity under explicit source definitions, not process authorisation or measured flow. All cases remain revision-bound. CLI, MCP and the browser support simultaneous steps. Contradictory assignments are rejected.

### Compare expected commands with an offline snapshot

External step and command tags are optional labels. A snapshot can be supplied manually or exported from another system; no connector is included. Example fictional snapshot:

```json
{
  "format": "dexpi-tag-snapshot",
  "schema_version": 1,
  "tags": {"Demo.Step": 20, "Demo.ValveCommand": true}
}
```

With matching external tag mappings in the matrix, run `dexpi-engineering matrix-compare-snapshot project.json matrix.json snapshot.json`. The report distinguishes matching and mismatching command bits, missing tags, invalid types, unknown steps and unevaluated conditions. It does not interpret a command bit as physical equipment feedback or actual flow.

### Excel activation matrix interchange

```bash
dexpi-engineering matrix-export-xlsx project.json --matrix matrix.json --out matrix.xlsx
dexpi-engineering matrix-import-xlsx project.json matrix.xlsx --out imported-matrix.json
```

Omit `--matrix` to generate a blank workbook bound to the project. Local server mode provides XLSX export/import buttons on the **Activation matrix** tab. Import replaces the working draft only and never writes an original. Excel is a normalized interchange template, not an arbitrary PLC spreadsheet parser:

| Sheet | Content |
| --- | --- |
| Project | Format, version, exact project SHA-256 (do not edit) |
| Sequences | Sequence ID, name and optional step tag |
| Steps | Sequence ID, integer step number and name |
| Activations | Step/object references, explicit Excel TRUE/FALSE, optional state, condition and command tag |
| Feedback | Object/state and distinct Boolean feedback tag |
| Review | Chunked JSON preserving route/isolation checks and review provenance (do not edit) |
| Objects | Reference catalog of exact sheet-scoped IDs and state names; ignored as input |

No guessed tag matches; formulas, cell errors, external links, macros, ambiguous/invalid rows and stale project hashes are refused. Workbook limit: 2 MiB compressed, 32 MiB expanded, 50,000 data rows per sheet. Missing activations remain unknown. Imported review cases are validated against the new draft's steps.

### Forbidden connections under simultaneous operation

Define explicit endpoint pairs that must stay disconnected for each reviewed combination of operating steps. A rule does not infer a product/CIP role from tag names. It checks all declared physical service labels, including cross-service paths through explicitly modeled internal chambers. Unlike the same-medium route viewer, this allows different service labels to be connected by a reviewed open internal state. Ambiguous mixed-medium junctions and unreviewed connections remain blocked.

Use the route page's **Forbidden process connections** section or `matrix-check-isolation project.json matrix.json`. Results are **fail** (a connected corridor exists), **indeterminate** (no corridor found but there are unknown states, unresolved directions, conditions or relevant structural findings), or **pass** (no modeled corridor and no detected uncertainty). A red corridor denotes the forbidden connection. Uncertainty is intentionally conservative across the project. These are engineering checks, never operational interlocks, proof of isolation, cleanliness or a replacement for validated process safety controls.

### Independent feedback and historical replay

![Offline replay and process validation illustration](docs/images/process-validation-overview.png)

Map each selectable port state of an object to its own Boolean feedback tag. Tags cannot be reused as command or step tags. Exactly one mapped bit must be true, and every bit must be present. All false, multiple true, wrong type or missing feedback is unknown; command bits do not substitute for physical-state feedback.

```bash
dexpi-engineering matrix-compare-feedback project.json matrix.json snapshot.json
dexpi-engineering matrix-replay project.json matrix.json history.csv --medium product --start SHEET SOURCE P --end SHEET DESTINATION P --out replay.json
```

Use the **PLC replay** tab for JSON snapshots, timestamped JSON history or wide CSV history. CSV requires a `timestamp` header followed by exact configured tag names. ISO 8601 timestamps must have a timezone and strictly increase. Step tags are integers; Boolean CSV tags use true/false or 0/1. Blank fields are missing, never carried forward. The JSON history format is `{"format":"dexpi-tag-history","schema_version":1,"frames":[{"timestamp":"2026-01-01T10:00:00Z","tags":{"Demo.Step":30,"Demo.Valve.Open":true}}]}`. The viewer shows command/feedback comparisons, selected steps, expected and feedback-indicated route coverage, and a sample-by-sample slider.

Limits: 500 samples, 2 MiB file input and 16 MiB generated report. No PLC/historian connector, resampling, automatic tag inference, interpolated motion or physical flow simulation. Replay compares the selected same-medium route; it does not automatically run every isolation rule on every history frame. Missing or unresolved graph states yield indeterminate route comparison. Command, feedback and route counts remain separate.

Try the [fictional process validation demo](examples/process-validation/README.md) with a deliberately conflicting CIP case and four historical samples.

## 7. Local AI / MCP

![Read-only MCP architecture illustration](docs/images/mcp-architecture.png)

Install the optional SDK:

```bash
python -m pip install '.[dexpi,mcp]'
```

An MCP-capable host that can launch local stdio processes can use a configuration similar to:

```json
{
  "mcpServers": {
    "dexpi-engineering": {
      "command": "/absolute/path/to/.venv/bin/dexpi-engineering",
      "args": ["mcp", "/absolute/path/to/project.json", "--matrix", "/absolute/path/to/matrix.json"]
    }
  }
}
```

Use the equivalent Windows executable path on Windows. The matrix argument is optional. Exact client configuration varies by host. The server uses a fixed local snapshot; restart it to load an updated revision. No model provider is configured, no network listener is opened, and tool calls cannot write data or choose arbitrary files.

| MCP tool | Purpose |
| --- | --- |
| `get_project` | Project revision and drawing summary |
| `get_equipment` | Sheet-scoped tagged objects, ports and states |
| `get_connections` | Physical connections and reviewed cross-sheet links |
| `get_connector_candidates` | Unconfirmed off-page candidates |
| `validate_topology` | Structural findings, paginated |
| `get_activation_matrix` | Expected sequence/step assignments |
| `find_process_route` | Complete structural or expected-step route coverage |
| `check_route_expectations` | Run reviewed named-leg route checks |
| `simulate_step` | Explicit step assignments and warnings |
| `check_forbidden_connectivity` | Run reviewed forbidden-connection cases |
| `compare_offline_feedback` | Compare an inert tag snapshot with mapped independent feedback |

The SDK stdio handshake and actual tool calls are tested in CI. A specific local language model or SCADA integration has not been tested; external tag names are opaque labels. Give access only to trusted local MCP clients, and remember that a client may forward returned process data to its configured model.

## 8. Local technical and audit logging

By default, CLI, local browser server and MCP events are written under `~/.dexpi-engineering/logs` (or `DEXPI_LOG_DIR`). Override with global options **before** the command:

```bash
dexpi-engineering --log-dir local-logs --log-level DEBUG serve-project project.json --matrix matrix.json --out reviewed
dexpi-engineering --log-dir local-logs logs --kind technical --level ERROR
dexpi-engineering --log-dir local-logs logs --kind audit --format csv
```

The **System logs** tab offers technical/audit stream selection, level filtering, refresh and JSON/CSV export. It is available in local server mode only. Technical JSONL records contain UTC timestamp, severity, fixed event/operation name, elapsed milliseconds, counts, outcome and exception class where available. DEBUG, INFO, WARNING, ERROR and CRITICAL levels are supported. Raw input payloads, drawing/tag identifiers, CLI arguments, tokens and exception message strings are not logged. The detailed error remains in the current CLI or browser response.

Technical streams rotate at 2 MiB with five backups **per process session**, so concurrently running local editor/MCP processes use separate streams. Older sessions are not automatically deleted; manage their retention on the engineering workstation. The central viewer reads recent tails of up to 100 technical files and limits the returned event count. Audit JSONL is separate, appended on successful file creation/review actions, never rotated or purged by the application, and contains revision digests where available. It is not a tamper-proof compliance archive. Audit-write failure is reported; an output may already have been written, so inspect it before retrying. Do not copy any real logs to Git.

## Windows portable build

For published builds, download the **Windows x64 ZIP** and SHA-256 checksum
from [GitHub Releases](https://github.com/aukeboskma/DEXPI-Engineering/releases).
Pre-releases are intended for engineering evaluation. Extract the ZIP and open
`DEXPI-Engineering.exe`; Python is not required for normal use.

Release maintainers: update the package version in `pyproject.toml`, open
and merge a reviewed pull request, and create a matching annotated tag from
the merged commit. For example, package version `0.7.0b1` corresponds to
`v0.7.0-beta.1`; stable version `1.0.0` corresponds to `v1.0.0`.
Optionally add English notes at `docs/releases/<tag>.md`.
Tag pushes trigger Windows build, frozen smoke tests and JavaScript editor
tests. The workflow publishes a release only after successful checks and
checksum verification, marking alpha, beta and release candidates as
pre-releases. Existing release assets are never overwritten by the workflow.

The **Windows portable build** GitHub Actions workflow produces an unsigned
Windows x64 development artifact. Download the artifact from a successful run,
extract the inner ZIP and keep the complete `DEXPI-Engineering` directory together.
Double-click `DEXPI-Engineering.exe`; use **Import DXF folder…**, select a project
JSON and optional activation matrix, or choose the bundled fictional demo.
Click **Start workspace** to open the local page in the default browser. Keep the launcher open during review.
The output folder is explicitly selected; each session writes new reviewed
drafts to a unique review directory, never over the original.

All existing commands remain available from PowerShell:

```powershell
.\DEXPI-Engineering.exe --help
.\DEXPI-Engineering.exe project-validate .\demo\project.json
.\DEXPI-Engineering.exe mcp .\demo\project.json --matrix .\demo\matrix.json
```

The desktop launcher can import a DXF folder or create a project from reviewed
process-context JSON files. Individual raw DXF conversion, DEXPI export and MCP
remain available through the CLI.
The portable package includes Python and dependencies; no separate Python setup
is required. It is not a single-file bundle: keeping the executable and
`_internal` together avoids extracting the runtime on every start. No
administrator privileges should be necessary. The local server binds only to
loopback and selects a free port, without a remote listener.

Build locally on a Windows x64 machine with Python 3.12:

```powershell
python -m pip install ".[dexpi,mcp,portable]"
python packaging/build_portable.py
python packaging/smoke_portable.py
```

The CI build uploads a ZIP and SHA-256 checksum only after frozen CLI, editor,
Excel, DEXPI and MCP smoke tests pass. See `README.txt` inside the ZIP.
The build is unsigned; verify the checksum and follow organizational application
approval procedures. No automatic update service, installer, signing or public
release is configured. Review project and bundled dependency licenses before
public redistribution. CI artifacts are retained for 30 days; published release
assets remain available unless the release is removed.

## Development

```bash
python -m pip install '.[dexpi,mcp]'
python -m unittest discover -s tests -v
npm ci --ignore-scripts
npm test
```

GitHub Actions runs Python DEXPI/MCP and JavaScript DOM tests on each push and pull request. Only fictional examples belong in this repository. Do not commit real drawings, plant identifiers, exports, PLC code or credentials. See [AGENTS.md](AGENTS.md).

Dependencies: ezdxf 1.4.5, NetworkX 3.x, openpyxl 3.1.5, defusedxml 0.7.1, optional pyDEXPI 2.3.0 and MCP Python SDK 1.30.0. No third-party project source code was copied. Review and choose a project license before public distribution.

### Optional DXF recognition settings

Set top-level `crossing_gap_length` to the expected break width in drawing units.
Zero or omission disables it. The importer proposes straight same-layer continuity
only for aligned ends around a single centered perpendicular pipe. Snap tolerance
also controls width and centering. Inspect `review_crossing_gap` findings before
using the draft. The crossing is not a branch. Unmarked objects can be missed.

Set `endpoint_ports_only` on a block rule to retain only port locations supported
by nearby pipe endpoints. Use this for variable equipment or valve configurations
without state definitions. Omit it to keep free ports available for manual review.

### Standalone text labels

Optional `text_tag_rules` entries specify `blocks`, `layers` and `prefixes`
as lists of names, plus positive `max_distance` and `margin` in drawing units.
Each block may appear in one rule. Attribute evidence takes priority.
A label must be unique on its sheet. Its alignment point and estimated text
center must independently select the same object, in both directions, with
the specified margin. Nearby valves compete even across block families.
Review `review_text_tag` findings and the source handles before using inferred
tags. Font substitution can change estimated text bounds.
