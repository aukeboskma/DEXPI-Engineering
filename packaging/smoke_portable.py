"""Exercise the actual frozen program, including browser assets, XLSX, DEXPI and MCP."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "dist" / "DEXPI-Engineering"
EXE = PACKAGE / ("DEXPI-Engineering.exe" if os.name == "nt" else "DEXPI-Engineering")


async def mcp_smoke(project, matrix, logs):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=str(EXE), args=["--log-dir", str(logs), "mcp", str(project), "--matrix", str(matrix)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert len(tools) == 11, tools
            result = await session.call_tool("get_project", {})
            assert not result.isError, result


def main():
    assert EXE.is_file(), EXE
    p, m = PACKAGE / "demo" / "project.json", PACKAGE / "demo" / "matrix.json"
    assert p.is_file() and m.is_file()

    with tempfile.TemporaryDirectory(prefix="dexpi-frozen-smoke-") as work:
        work = Path(work)
        logs = work / "logs"

        def run(*args, expected=0, json_result=False):
            result = subprocess.run([str(EXE), "--log-dir", str(logs), *map(str, args)],
                                    text=True, encoding="utf-8", capture_output=True,
                                    cwd=work, env={**os.environ, "PYTHONUTF8": "1"}, timeout=120)
            if result.returncode != expected:
                raise RuntimeError(f"{args[0]} exited {result.returncode}: {result.stderr}\n{result.stdout}")
            return json.loads(result.stdout) if json_result else result.stdout

        assert "project-route" in run("--help")
        report = run("matrix-check-routes", p, m, json_result=True)
        assert report["counts"] == {"pass": 4}, report
        html = work / "review.html"
        run("project-editor", p, "--matrix", m, "--out", html)
        assert "DEXPI Engineering" in html.read_text(encoding="utf-8")
        xlsx, imported = work / "matrix.xlsx", work / "imported.json"
        run("matrix-export-xlsx", p, "--matrix", m, "--out", xlsx)
        run("matrix-import-xlsx", p, xlsx, "--out", imported)
        assert run("matrix-check-routes", p, imported, json_result=True)["counts"] == {"pass": 4}
        multi = work / "multi"
        subprocess.run([sys.executable, str(ROOT / "examples" / "multi-drawing" / "generate.py"), str(multi)],
                       cwd=work, check=True)
        project, matrix = multi / "project.json", multi / "matrix.json"
        # This fictional reviewed, cross-sheet demo has no blocking findings.
        export = work / "export"
        run("project-export", project, "--out", export)
        assert (export / "draft-project.xml").is_file()
        ledger = json.loads((export / "translation-ledger.json").read_text(encoding="utf-8"))
        assert ledger["roundtrip"]["offpage_references_checked"] == 2, ledger["roundtrip"]
        # Generate fictional DXFs on the build host; exercise the frozen importer.
        sys.path.insert(0, str(ROOT / "tests"))
        from test_dxf_import import make_drawing
        from dexpi_engineering.import_wizard import TEMPLATE
        folder = work / "dxf-folder"
        folder.mkdir()
        rules = work / "rules.json"
        rules.write_text(json.dumps(TEMPLATE), encoding="utf-8")
        for n in range(42):
            make_drawing(folder / f"S{n:02d}.DXF", n,
                         (f"LINE-{n-1}", f"S{n-1:02d}") if n else None,
                         (f"LINE-{n}", f"S{n+1:02d}") if n < 41 else None)
        batch = work / "batch"
        report = run("project-import-dxf", folder, "--rules", rules, "--id",
                     "Fictional 42", "--out", batch, json_result=True)
        assert (report["imported"], report["failed"]) == (42, 0), report
        candidates = run("project-candidates", batch / "project.json", json_result=True)
        assert len(candidates) == 41, candidates
        asyncio.run(asyncio.wait_for(mcp_smoke(project, matrix, logs), timeout=120))
        # On the Windows build host also instantiate the actual bundled Tk
        # widgets and start/fetch/stop the local workspace, without a browser.
        if os.name == "nt":
            gui = subprocess.run([str(EXE), "--desktop-self-test"], text=True, encoding="utf-8",
                                 cwd=work, capture_output=True, timeout=60,
                                 env={**os.environ, "PYTHONUTF8": "1", "DEXPI_LOG_DIR": str(logs)})
            if gui.returncode or "PASS: frozen desktop launcher" not in gui.stdout:
                raise RuntimeError(f"Desktop smoke failed: {gui.returncode}: {gui.stderr}\n{gui.stdout}")
        print("PASS: frozen CLI, ring coverage, HTML assets, XLSX round-trip, DEXPI round-trip, 42-DXF folder import and MCP stdio")


if __name__ == "__main__":
    main()
