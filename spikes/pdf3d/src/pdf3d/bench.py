"""Run a JSON plan of builds. Each build runs in its own process so time and memory are isolated.

Plan format: {"inputs": {"alias": "path-or-table:6", ...},
              "runs": [{"id": "...", "input": "alias", "args": ["-f", "u3d", "--tol", "0.1"]}, ...]}
Paths may use ${PLANOS}, expanded from the environment variable of the same name.
Peak memory is the maximum, over 50 ms samples, of the summed RSS of the process and its children
(Python + IDTFConverter or mesh2prc), measured with psutil.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from string import Template

import psutil


def _tree_rss(proc: psutil.Process) -> int:
    total = 0
    try:
        procs = [proc, *proc.children(recursive=True)]
    except psutil.NoSuchProcess:
        return 0
    for p in procs:
        with contextlib.suppress(psutil.NoSuchProcess):
            total += p.memory_info().rss
    return total


def run_one(source: str, args: list[str], out_pdf: Path) -> dict[str, object]:
    cmd = [sys.executable, "-m", "pdf3d.cli", "build", source, "-o", str(out_pdf), *args]
    t0 = time.perf_counter()
    child = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    ps = psutil.Process(child.pid)
    peak = 0
    while child.poll() is None:
        peak = max(peak, _tree_rss(ps))
        time.sleep(0.05)
    wall = time.perf_counter() - t0
    stdout, stderr = child.communicate()
    if child.returncode != 0:
        return {"error": stderr[-800:], "wall_s": round(wall, 2)}
    res: dict[str, object] = json.loads(stdout.strip().splitlines()[-1])
    res.pop("peak_rss_children_mb", None)  # fork-inflated, replaced by the sampled tree peak
    res["wall_s"] = round(wall, 2)
    res["peak_tree_rss_mb"] = round(peak / 2**20, 1)
    return res


def bench(plan_path: Path, outdir: Path) -> int:
    plan = json.loads(plan_path.read_text())
    env = dict(os.environ)
    inputs = {k: Template(v).safe_substitute(env) for k, v in plan["inputs"].items()}
    outdir.mkdir(parents=True, exist_ok=True)
    results_path = outdir / "results.jsonl"
    failures = 0
    with results_path.open("a") as fh:
        for run in plan["runs"]:
            out_pdf = outdir / f"{run['id']}.pdf"
            res = run_one(inputs[run["input"]], run["args"], out_pdf)
            res = {"id": run["id"], "input": run["input"], "args": " ".join(run["args"]), **res}
            if "error" in res:
                failures += 1
            elif not run.get("keep", False):
                out_pdf.unlink(missing_ok=True)
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            print(json.dumps(res), flush=True)
    return 1 if failures else 0
