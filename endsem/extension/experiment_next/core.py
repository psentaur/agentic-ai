from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE = PROJECT / "work/latest/agentic"
DEFAULT_OUTPUT = PROJECT / "outputs/experiment-next"
EXPECTED_CONTEXT = "81bd32954a6ad50504de6caa79d20263bc9c4abafc57078494fa37844893ab30"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)


def now():
    return datetime.now(timezone.utc).isoformat()


def extension_fingerprint():
    return {p.name: sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))}


def snapshot(source):
    """Scientific inputs only; excludes derived analysis, bytecode, and historic errors."""
    source = Path(source)
    paths = [*sorted((source / "study").glob("*.py")), source / "configs/local-nf4.json",
             source / "data/manifest.json", source / "data/records.jsonl",
             *sorted((source / "data/raw").rglob("*.tsv")),
             *sorted((source / "results/local-nf4-v1/raw").glob("*.json*"))]
    return {str(path.relative_to(source)).replace("\\", "/"): sha(path)
            for path in paths if path.is_file()}


def load_experiment(source):
    source = Path(source).resolve()
    if "study" in sys.modules and Path(sys.modules["study"].__file__).resolve().parent.parent != source:
        raise ValueError("A different study package is already imported; use a fresh process")
    sys.path.insert(0, str(source))
    from study.common import context_hash, load_config
    from study.data import load_data
    from study.results import load_scored
    config = load_config(source / "configs/local-nf4.json")
    manifest, records = load_data(config, source / "data")
    fingerprint = context_hash(config, manifest)
    if fingerprint != EXPECTED_CONTEXT:
        raise ValueError("Frozen source/config/data do not match the pilot. Preserve LF bytes; do not bypass the fingerprint.")
    results = source / "results/local-nf4-v1"
    rows = load_scored(config, manifest, records, results)
    if any(row["split"] != "development" for row in rows):
        raise ValueError("This extension currently permits development analysis only; test outcomes must remain locked")
    return config, manifest, records, rows, results


def complete_questions(config, manifest, records, rows, scope, model_filter=None):
    """Only include entire 46-condition blocks; reject an incomplete requested scope."""
    from study.prompts import build_grid
    wanted = set(manifest["splits"][scope])
    if model_filter is not None and model_filter not in config['models']:
        raise ValueError('Unknown model filter')
    expected = build_grid(config, manifest, records, scope, EXPECTED_CONTEXT,model_filter)
    present = {row["experiment_id"] for row in rows}
    if not {row["experiment_id"] for row in expected} <= present:
        raise ValueError(f"The {scope} grid is incomplete; do not silently drop missing blocks")
    return sorted([row for row in records if row["problem_id"] in wanted],
                  key=lambda row: (row["problem_id"], row["language"]))
