"""Unpack the actual distribution, not a copy of the development tree."""

import importlib.util
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("distribution", ROOT / "package.py")
distribution = importlib.util.module_from_spec(spec)
spec.loader.exec_module(distribution)


def test_clean_delivery(tmp_path):
    distribution.build(tmp_path)
    for name in ("skill", "plugin"):
        with ZipFile(tmp_path / f"br-legal-{name}.zip") as archive:
            assert archive.testzip() is None
            for member in archive.namelist():
                assert not any(p in member for p in ("..", "private", ".env", ".git/", "__pycache__"))
                data = archive.read(member)
                forbidden = [b"/" + b"Users/", b"BEGIN " + b"PRIVATE KEY", b"PRIVATE" + b" CERTIFICATE"]
                assert all(marker not in data for marker in forbidden)
            dest = tmp_path / name
            archive.extractall(dest)
        folder = dest / ("br-legal" if name == "skill" else "skills/br-legal")
        assert (folder / "SKILL.md").is_file()
        p = subprocess.run(
            [sys.executable, "scripts/run.py", "list"], cwd=folder, check=True, capture_output=True
        )
        assert len(json.loads(p.stdout)) == 8
        if name == "plugin":
            config = json.loads((dest / ".mcp.json").read_text())["br-legal"]
            assert (dest / config["args"][-1].removeprefix("${CLAUDE_PLUGIN_ROOT}/")).is_file()


def test_license_ships_in_both_archives(tmp_path):
    distribution.build(tmp_path)
    license_text = (ROOT / "LICENSE").read_bytes()
    with ZipFile(tmp_path / "br-legal-skill.zip") as archive:
        assert archive.read("br-legal/LICENSE") == license_text
        assert "br-legal/SKILL.md" in archive.namelist()
    with ZipFile(tmp_path / "br-legal-plugin.zip") as archive:
        assert archive.read("LICENSE") == license_text


def test_release_versions_agree():
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = [p["version"] for p in lock["package"] if p["name"] == project["name"]]
    assert project["name"] == "br-legal-local"
    assert plugin["version"] == project["version"] == "0.2.0"
    assert locked == ["0.2.0"]
