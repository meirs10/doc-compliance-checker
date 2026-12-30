"""Copies the code the Agent Skill needs into its folder, so that the folder works
without this repo. Run it after changing one of these files:

    uv run python sync_skill.py
"""

from pathlib import Path

APP = Path(__file__).parent / "app"
COPY = APP.parents[1] / ".claude" / "skills" / "check-document" / "scripts" / "app"

SHARED = [
    "contracts.py",
    "tokens.py",
    "documents/charts.py",
    "documents/completeness.py",
    "documents/ocr.py",
    "documents/ooxml.py",
    "documents/reader.py",
    "judging/chunks.py",
]


def sync() -> None:
    for name in SHARED:
        target = COPY / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((APP / name).read_bytes())


if __name__ == "__main__":
    sync()
