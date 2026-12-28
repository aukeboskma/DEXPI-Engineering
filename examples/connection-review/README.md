# Fictional connection-review demo

Five imaginary tanks, two open ends and one complete pipe. The first connection has reversed CAD vertex order to exercise the orientation check.

From the repository root, after installation:

```bash
dexpi-engineering bridge examples/demo.dxf --model examples/connection-review/model.json --shell examples/connection-review/shell.json --geometry examples/connection-review/geometry.json --out demo-bridge
dexpi-engineering serve-editor demo-bridge/process-context.json --ledger demo-bridge/translation-ledger.json --geometry examples/connection-review/geometry.json --out demo-corrected
```

The example DXF is used only as a stand-in identity input; the JSON geometry is a separate fictional test drawing. A bridge exit code of 2 is expected because of the open ends. Run the second command independently.

Try selecting the first open end, then the second open end, and record a fictional review reason. The local validator should report no mandatory XML errors and let you apply the proposal. Alternatively connect to the free tank port, or branch on the complete pipe. To try another independent scenario, restart the server with a new output directory. Never use these example links as actual process design.
