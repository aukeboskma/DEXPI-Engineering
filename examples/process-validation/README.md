# Fictional process validation

This example adds a separate cleaning supply to the fictional parallel ring. It contains two simultaneous sequences, a deliberately forbidden product/CIP connection, independent Boolean feedback mappings and four timestamped history samples. No production data is included.

![Illustrated expected versus feedback-indicated routes](../../docs/images/process-validation-overview.png)

From the repository root, install the package, then generate a fresh demo:

```bash
python -m pip install ".[dexpi,mcp]"
python examples/process-validation/generate.py process-validation-demo
dexpi-engineering serve-project process-validation-demo/project.json --matrix process-validation-demo/matrix.json --out process-validation-review
```

Open http://127.0.0.1:8766/. Try:

1. **Activation matrix** — Export XLSX, inspect the normalized sheets, then import the workbook back into the draft. The `Project` and `Review` sheets preserve revision identity and review metadata; `Objects` is a reference catalog.
2. **Route viewer** — Choose product, source `RING / TA100100 / P`, destination `RING / TA100200 / P`. Select **TRANSFER / 30** and **CLEANING / 0** (multi-select; use Ctrl/Cmd as needed). Trace both legs. Experiment with other combinations.
3. **Forbidden process connections** — Run isolation checks. One case passes (cleaning supply isolated), one intentionally fails (cleaning valve open). Show the evidence to highlight the forbidden corridor in red.
4. **PLC replay** — Choose the same product endpoints and upload `history.csv`. Use the next/previous buttons or slider and toggle expected/feedback-indicated routes. Sample 1 matches; sample 2 reports a route mismatch (second leg physically indicated closed while command is open); sample 3 is indeterminate (missing feedback); sample 4 matches.
5. The feedback object/tag mappings can be edited in the activation matrix tab. Reports can be exported to JSON locally.

CLI equivalents:

```bash
dexpi-engineering matrix-export-xlsx process-validation-demo/project.json --matrix process-validation-demo/matrix.json --out process-validation-demo/matrix.xlsx
dexpi-engineering matrix-import-xlsx process-validation-demo/project.json process-validation-demo/matrix.xlsx --out process-validation-demo/imported-matrix.json
dexpi-engineering matrix-check-routes process-validation-demo/project.json process-validation-demo/imported-matrix.json
dexpi-engineering matrix-check-isolation process-validation-demo/project.json process-validation-demo/matrix.json
dexpi-engineering matrix-replay process-validation-demo/project.json process-validation-demo/matrix.json process-validation-demo/history.csv --medium product --start RING TA100100 P --end RING TA100200 P --out process-validation-demo/replay.json
```

The last two commands intentionally exit with code 2 because the demo includes a conflict and unknown/mismatching samples. No file is overwritten. No live PLC or physical-flow model is involved. Connectivity results do not prove process segregation or safety.
