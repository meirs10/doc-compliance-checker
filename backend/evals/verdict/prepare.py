"""Turns all seven labelled Word files into frozen JSON files, with the steps of
evals/scan/prepare.py. Checks that the four documents of the first pass come out
the same, because its saved results refer to their block IDs.

Needs app/documents, evals/dataset and evals/pictures, so run it from a backend
folder that has them: uv run python PATH_TO/evals/verdict/prepare.py
"""

import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).parent
SCAN = HERE.parent / "scan"

spec = importlib.util.spec_from_file_location("scan_prepare", SCAN / "prepare.py")
scan_prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan_prepare)

if __name__ == "__main__":
    scan_prepare.TARGET = HERE / "documents"
    scan_prepare.TARGET.mkdir(exist_ok=True)
    pictures = json.loads(scan_prepare.PICTURES.read_text(encoding="utf-8"))
    for source in sorted(scan_prepare.DATASET.glob("*.docx")):
        name = source.stem
        texts = {
            r["image_id"]: scan_prepare.picture_text(r) for r in pictures if r["document"] == name
        }
        scan_prepare.prepare(name, texts)
        used = SCAN / "documents" / f"{name}.json"
        if used.exists():
            new = scan_prepare.TARGET / f"{name}.json"
            same = json.loads(used.read_text("utf-8")) == json.loads(new.read_text("utf-8"))
            print("  same as in the first pass" if same else "  DIFFERS FROM THE FIRST PASS")
