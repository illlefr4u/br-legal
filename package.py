"""Build local distribution archives from explicit file lists, with no git or private data."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
SKILL = Path("skills/br-legal")
CORE = ["__init__", "base", "deadlines", "dockets", "laws", "research", "tools"]
PORTABLE = [
    "SKILL.md",
    "references/sources.md",
    "references/deadlines.md",
    "references/procedure.md",
    "scripts/requirements.txt",
    "scripts/run.py",
    *[f"scripts/brlegal/{n}.py" for n in CORE],
]
PLUGIN = [
    "LICENSE",
    "README.md",
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".mcp.json",
    "pyproject.toml",
    "uv.lock",
    "package.py",
    "tests/test_contracts.py",
    "tests/test_transports.py",
    "tests/test_distribution.py",
    *[str(SKILL / x) for x in [*PORTABLE, "scripts/server.py"]],
]


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    for name, base, prefix, files in [
        ("br-legal-skill", SKILL, "br-legal/", PORTABLE),
        ("br-legal-plugin", Path("."), "", PLUGIN),
    ]:
        # The licence lives at the repository root, outside the skill folder.
        shipped = [(entry, base / entry) for entry in files]
        if base == SKILL:
            shipped.append(("LICENSE", Path("LICENSE")))
        target = out / f"{name}.zip"
        with ZipFile(target.with_suffix(".tmp"), "w") as archive:
            for entry, path in sorted(shipped):
                src = ROOT / path
                if src.resolve() != src or not src.is_file():
                    raise ValueError(f"Missing or linked file: {entry}")
                item = ZipInfo(prefix + entry)
                item.external_attr = 0o100644 << 16
                archive.writestr(item, src.read_bytes(), compress_type=ZIP_DEFLATED)
        target.with_suffix(".tmp").replace(target)


if __name__ == "__main__":
    build(ROOT / "dist")
