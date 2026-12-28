"""Build a portable directory on the current OS; CI runs this on Windows x64."""
import importlib.metadata as md
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "DEXPI-Engineering"


def main():
    dist = ROOT / "dist"
    target = dist / NAME
    if target.exists():
        raise SystemExit(f"Remove or move the existing build directory first: {target}")
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dexpi-package-") as work:
        args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                "--onedir", "--console", "--noupx", "--name", NAME,
                "--distpath", str(dist), "--workpath", str(Path(work) / "build"),
                "--specpath", work,
                "--paths", str(ROOT / "src"),
                "--collect-data", "dexpi_engineering",
                "--collect-data", "ezdxf",
                "--collect-all", "pydexpi",
                "--collect-data", "mcp",
                "--collect-submodules", "mcp.server",
                "--collect-submodules", "mcp.shared",
                "--exclude-module", "mcp.cli",
                "--recursive-copy-metadata", "pydexpi",
                "--recursive-copy-metadata", "mcp",
                "--copy-metadata", "dexpi-engineering",
                str(ROOT / "packaging" / "entrypoint.py")]
        subprocess.run(args, cwd=ROOT, check=True)
    shutil.copytree(ROOT / "examples" / "parallel-routes", target / "demo")
    shutil.copy2(ROOT / "packaging" / "PORTABLE-README.txt", target / "README.txt")
    notices = target / "dependency-notices"
    notices.mkdir()
    inventory = []
    for package in sorted(md.distributions(), key=lambda p: p.metadata.get("Name", "").lower()):
        name = package.metadata.get("Name", "unknown")
        inventory.append({"name": name, "version": package.version,
                          "license": package.metadata.get("License-Expression") or package.metadata.get("License")})
        # Copy available notice files (including build tools conservatively).
        for f in package.files or []:
            if ".dist-info" not in str(f) or not any(word in f.name.lower() for word in ("license", "copying", "notice", "authors")):
                continue
            path = Path(package.locate_file(f))
            if path.is_file():
                dest = notices / name / f.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest = dest.with_name(str(len(list(dest.parent.iterdir()))) + "-" + f.name)
                shutil.copy2(path, dest)
    (target / "build-info.json").write_text(json.dumps({
        "version": md.version("dexpi-engineering"), "platform": platform.platform(),
        "architecture": platform.machine(), "python": platform.python_version(),
        "dependencies": inventory}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Portable build: {target}")


if __name__ == "__main__":
    main()
