from __future__ import annotations

import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys

from .core import EXPECTED_CONTEXT, load_experiment, now, read_json, snapshot, write_csv, write_json


def runtime_readiness(results, source):
    required = read_json(results / "raw/environment.json")["versions"]
    installed = {}
    for name in required:
        try:
            installed[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            installed[name] = None
    matches = installed == required
    try:
        process = subprocess.run([sys.executable, "-u", "-c",
                                  "import json,torch; print(json.dumps({'cuda_available':torch.cuda.is_available(),'torch':torch.__version__,'cuda_build':torch.version.cuda}))"],
                                 capture_output=True, text=True, timeout=45)
        import json
        gpu_python = json.loads(process.stdout.strip().splitlines()[-1]) if process.returncode == 0 else {"error": "PyTorch probe failed"}
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        gpu_python = {"error": "PyTorch probe did not return valid metadata"}
    free = shutil.disk_usage(source).free
    blockers = []
    if os.name != "posix":
        blockers.append("The unchanged generation code uses POSIX fcntl locks. Run this frozen pipeline in Linux/Colab; no Windows lock shim has been introduced.")
    if not matches:
        blockers.append("Installed inference package versions do not match the recorded pilot environment.")
    if not gpu_python.get("cuda_available"):
        blockers.append("This Python runtime has no usable CUDA backend.")
    if free < 30 * 1024 ** 3:
        blockers.append("Less than the recommended 30 GiB free for a fresh GPU environment, both unquantized downloads and temporary files. This estimate is conservative and cache-dependent.")
    return {"python": sys.version, "platform": platform.platform(), "python_executable": sys.executable,
            "probe_scope": "Only the Python runtime executing this audit; a separate WSL GPU environment can be ready even if the Windows Python probe is not.",
            "required_versions": required, "installed_versions": installed, "versions_match": matches,
            "torch_probe": gpu_python, "free_disk_gib": round(free / 1024 ** 3, 2),
            "blockers": blockers, "ready_for_local_resume": not blockers,
            "note": "No package installation, model download, GPU inference, or Jev request is performed by this check."}


def audit(source, output):
    config, manifest, records, rows, results = load_experiment(source)
    from study.prompts import build_grid
    from study.results import coverage
    before = snapshot(source)
    seen = {r["experiment_id"] for r in rows}
    planned = build_grid(config, manifest, records, "development", EXPECTED_CONTEXT)
    pending = [r for r in planned if r["experiment_id"] not in seen]
    report = {"created_at": now(), "context_hash": EXPECTED_CONTEXT,
              "coverage": coverage(config, manifest, records, rows),
              "completed_per_model": {m: sum(r["model"] == m for r in rows) for m in config["models"]},
              "pending_development_per_model": {m: sum(r["model"] == m for r in pending) for m in config["models"]},
              "runtime": runtime_readiness(results, source),
              "jev_access": "Not available, as reported by the user. No live Jev calls have been made by this implementation.",
              "source_files": before}
    write_csv(output / "pending-development.csv", [{k: row[k] for k in
        ("experiment_id", "model", "problem_id", "language", "reasoning_language", "budget", "seed")} for row in pending])
    write_json(output / "audit.json", report)
    if before != snapshot(source):
        raise RuntimeError("Scientific source files changed during the read-only audit")
    return report
