"""Run the audited StarryNet sweep serially, resuming from validated trials."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]


def run_trial(root, side, duration, mode, seed):
    trial = root / f"{side}x{side}-{mode}-{seed}"
    trial.mkdir(exist_ok=True)
    if (trial / "complete.json").is_file():
        print(f"Verified previously: {trial.name}", flush=True)
        return
    existing = subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", "name=ovs_container"], text=True)
    if existing.strip():
        raise RuntimeError("Existing StarryNet containers prevent starting a clean trial")
    identifier = uuid.uuid4().hex[:8]
    suffix = f"p5-{trial.name}-{identifier}"
    attempt = trial / identifier
    attempt.mkdir()
    config = ROOT / ("config.json" if mode == "ospf" else "config_sdn.json")
    shutil.copy(config, attempt / "base_config.json")
    env = dict(os.environ, PYTHONUNBUFFERED="1", ORBITGRAPH_HANDOVER_PILOT="baseline",
               ORBITGRAPH_AUDIT_NETEM="1", SDN_PROACTIVE_HANDOVER="1", SDN_FULL_REINSTALL="0")
    for variable in ("ORBITGRAPH_HANDOVER_TICK", "ORBITGRAPH_HANDOVER_STOP_AFTER_TARGET",
                     "ORBITGRAPH_HANDOVER_ISOLATE_PROBE"):
        env.pop(variable, None)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    cmd = [sys.executable, "-m", "experiments.compare_single_run", "--profile", "full",
           "--mode", mode, "--orbits", str(side), "--sats", str(side),
           "--duration", str(duration), "--seed", str(seed), "--suffix", suffix]
    (attempt / "inputs.json").write_text(json.dumps({
        "command": cmd, "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    }, indent=2) + "\n")
    print(f"Starting {trial.name} at {attempt}", flush=True)
    start = time.monotonic()
    with (attempt / "console.log").open("w") as log:
        result = subprocess.run(cmd, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    console = (attempt / "console.log").read_text(errors="replace")
    marker = re.search(r"^BATCH_ARTIFACT_DIR=(.+)$", console, re.M)
    artifacts = ROOT / f"starlink-{side}-{side}-550-53-grid-LeastDelay-{suffix}"
    if artifacts.exists():
        shutil.move(artifacts, attempt / "artifacts")
    data = attempt / "artifacts"
    if (result.returncode or not marker or "Traceback (most recent call last)" in console
            or "[P5] Verified Docker default route removal" not in console
            or "[P5] refreshed" not in console):
        raise RuntimeError(f"Trial did not finish cleanly: {attempt / 'console.log'}")
    counts = json.loads((data / "handover_ping_counts.json").read_text())
    if counts["post_init"]["transmitted"] is None or counts["steady"]["transmitted"] is None:
        raise RuntimeError(f"Missing baseline or steady probe denominator: {attempt}")
    for pattern in ("outage-*.txt", "pilot-probe-*.txt"):
        logs = list(data.glob(pattern))
        if len(logs) != 1 or "icmp_seq=" not in logs[0].read_text():
            raise RuntimeError(f"Missing continuous probe data: {attempt}")
    qdiscs = [json.loads(line) for line in (data / "handover_qdisc.jsonl").read_text().splitlines()]
    if not qdiscs or any("loss 1%" not in qdisc for row in qdiscs for qdisc in row["qdiscs"].values()):
        raise RuntimeError(f"Unexpected ground-link qdisc: {attempt}")
    complete = {"attempt": identifier, "elapsed_s": round(time.monotonic() - start, 2),
                "steady_counts": counts["steady"]}
    staged = trial / ".complete.json"
    staged.write_text(json.dumps(complete, indent=2) + "\n")
    staged.replace(trial / "complete.json")
    print(f"Completed {trial.name} in {complete['elapsed_s']} s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "runs/priority5")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    plan = json.loads((ROOT / "simulation_paper.json").read_text())
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for grid in plan["constellations"]:
            side = int(grid["size"].split("x")[0])
            if args.pilot and side not in (5, 8, 10):
                continue
            reps = 1 if args.pilot else plan["reps"]
            for seed in range(plan["base_seed"] + 1, plan["base_seed"] + reps + 1):
                for mode in plan["modes"]:
                    run_trial(root, side, grid["duration"], mode, seed)


if __name__ == "__main__":
    main()
