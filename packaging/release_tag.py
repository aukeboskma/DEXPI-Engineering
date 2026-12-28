"""Validate release tag and installed package version before packaging."""
import importlib.metadata
import re
import sys


def release_metadata(tag, installed_version):
    """Match SemVer release tags to canonical PEP 440 package versions."""
    match = re.fullmatch(
        r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
        r"(?:-(alpha|beta|rc)\.(0|[1-9][0-9]*))?", tag
    )
    if not match:
        raise ValueError("Expected vMAJOR.MINOR.PATCH[-alpha.N|-beta.N|-rc.N]")
    major, minor, patch, stage, number = match.groups()
    expected = f"{major}.{minor}.{patch}"
    if stage:
        expected += {"alpha": "a", "beta": "b", "rc": "rc"}[stage] + number
    if installed_version != expected:
        raise ValueError(f"Tag {tag} requires package version {expected}, got {installed_version}")
    return {"version": tag[1:], "prerelease": "true" if stage else "false"}


if __name__ == "__main__":
    try:
        for key, value in release_metadata(sys.argv[1], importlib.metadata.version("dexpi-engineering")).items():
            print(f"{key}={value}")
    except (ValueError, IndexError) as exc:
        raise SystemExit(str(exc))
