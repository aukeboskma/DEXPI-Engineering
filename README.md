# DEXPI Engineering — 0.3.0

A standalone, offline DXF-to-DEXPI engineering toolkit. Extract tagged assets, inspect source geometry, bridge an existing port-level model to DEXPI 2.0.1, and review missing connections in a browser.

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

## Development

```bash
python -m pip install '.[dexpi]'
python -m unittest discover -s tests -v
npm ci --ignore-scripts
npm test
```

GitHub Actions runs tests on each push and pull request. Only fictional examples belong in this repository. Do not commit real drawings, plant identifiers, exports, PLC code or credentials. See [AGENTS.md](AGENTS.md).

Dependencies: ezdxf 1.4.5, optional pyDEXPI 2.3.0. No third-party project source code was copied. Review and choose a project license before public distribution.
