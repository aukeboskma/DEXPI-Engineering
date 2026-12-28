DEXPI Engineering — Windows portable development build

1. Extract the entire ZIP into a local folder (do not run directly inside ZIP).
2. Open DEXPI-Engineering.exe.
3. Use Import DXF folder to create a draft project, or choose an existing project JSON and optional activation matrix JSON,
   or click Load fictional demo. Choose an existing local output folder.
4. Click Start workspace. The default browser opens a local engineering page.
5. Keep the launcher open. Save/export reviews before stopping or closing.

Original input files are never overwritten. New reviewed outputs appear in
a unique review folder under the chosen output folder. Technical/audit logs
default to %USERPROFILE%\.dexpi-engineering\logs (DEXPI_LOG_DIR can override).

The executable also supports the full command-line interface:
  .\DEXPI-Engineering.exe --help
  .\DEXPI-Engineering.exe project-validate .\demo\project.json
  .\DEXPI-Engineering.exe mcp .\demo\project.json --matrix .\demo\matrix.json

Raw DXF extraction, DEXPI export and MCP are command-line operations as before.
The launcher can create a project from reviewed process-context JSON files.
This application is offline; the browser connects to loopback only.
No PLC connection or writes are provided.

Keep _internal, demo and the executable together. No Python installation or
administrator privileges are required for normal use. This development build
is unsigned; Windows or organizational security controls may flag it. Do not
disable security controls; verify the archive checksum and consult your IT team.
The dependency inventory and available notices are included for review.
Do not redistribute the development artifact publicly before licensing review.
