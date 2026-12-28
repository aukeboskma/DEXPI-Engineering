# Parallel legs and ring demo

This fully fictional network contains two valve-controlled parallel legs, common feed and destination pipes, a side branch and a loop attached at one junction. No plant data is included.

After installing from the repository root:

```bash
dexpi-engineering --log-dir demo-logs serve-project examples/parallel-routes/project.json --matrix examples/parallel-routes/matrix.json --out demo-ring-review
```

Open http://127.0.0.1:8766/. Under **Route viewer**, choose product medium, `RING / TA100100 / P` and `RING / TA100200 / P`. Select the TRANSFER step:

- 10: only Leg 1.
- 20: only Leg 2.
- 30: both legs, highlighted together.
- 40: no source-to-destination path.

The side branch and the attached loop are reachable but not on a simple source-to-destination path. They appear in orange dashed lines when enabled. The green dashed transitions inside components represent explicit port-group connectivity, not native CAD graphics or measured flow.

Under **Expected route checks**, click **Run all checks** to compare all four cases. For an intentional failure test, change step 20's Leg 1 valve to open in the activation matrix and rerun: the checker should list Leg 1 as unexpected. Leave the example files unchanged; export or save a reviewed matrix to a new file.

Open **System logs** to review technical events and audit records. The same operations can be run with the CLI:

```bash
dexpi-engineering --log-dir demo-logs matrix-check-routes examples/parallel-routes/project.json examples/parallel-routes/matrix.json
dexpi-engineering --log-dir demo-logs logs --kind technical --level INFO
```

All results remain draft expected structural connectivity; not measured flow, direction, hydraulic capacity or safety approval.
