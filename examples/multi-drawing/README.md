# Fictional multi-drawing demo

Two independent drawings contain a source tank, a valve, a destination tank and a pair of labelled off-page connectors. All identifiers and data are fictional. The valve has explicit open and closed port states.

After installing the package with DEXPI support, run this from the repository root:

```bash
python examples/multi-drawing/generate.py multi-drawing-demo
```

Open `multi-drawing-demo/connection-review.html` to review the matching unlinked connector pair. The generated `project-workspace.html` shows the linked revision and its activation matrix. For live validation and route tracing use the loopback server:

```bash
dexpi-engineering serve-project multi-drawing-demo/project.json --matrix multi-drawing-demo/matrix.json --out demo-reviewed
```

Open http://127.0.0.1:8766/. In **Route viewer**, choose product medium, `A / SOURCE / P` and `B / DESTINATION / P`. Select step 10 (Idle) and trace: no path exists through the closed valve. Select step 20 (Transfer): the explicit open valve state allows a path across both drawings. This is expected connectivity only, not a physical simulation.

The generated `dexpi/draft-project.xml` includes the two reviewed DEXPI numbered off-page references. The accompanying ledger verifies all physical pipes and both references after strict XML reload.

Try the read-only local MCP server:

```bash
dexpi-engineering mcp multi-drawing-demo/project.json --matrix multi-drawing-demo/matrix.json
```

It communicates over standard input/output with an MCP client, not via a browser. No controller writes or network listener.
