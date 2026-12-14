"""Unpack the actual distribution, not a copy of the development tree."""

import importlib.util
import json
import subprocess
import sys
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
