"""Run the audited StarryNet sweep serially, resuming from validated trials."""

import argparse
from contextlib import ExitStack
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


def validate_gap_control(root, seed):
    """A coverage gap must remain unreachable with the Docker fallback removed."""
    from experiments.outage import parse_probe

    for mode in ("ospf", "sdn"):
        trial = root / f"8x8-{mode}-{seed}"
        marker = trial / "complete.json"
        if not marker.is_file():
            raise RuntimeError(f"Run the 66-node pilot before the full sweep: {trial}")
        data = trial / json.loads(marker.read_text())["attempt"] / "artifacts"
        events = [json.loads(line) for line in (data / "handover_pilot.jsonl").read_text().splitlines()]
        gap = next(event for event in events if event["tick"] == 193)
        teardown = [json.loads(line) for line in (data / "handover_teardown.jsonl").read_text().splitlines()]
        gap_end = next(event["teardown_end"] for event in teardown if event["tick"] == 193)
        start = gap_end + gap["epoch_offset"]
        samples = parse_probe(str(data / "pilot-probe-65-66-50hz.txt"))
        observations = [ok for stamp, ok in samples if start + 10 <= stamp < start + 12]
        if not observations or any(observations):
            raise RuntimeError(f"66-node coverage-gap validation failed for {mode}: {trial}")
        print(f"Validated {mode} coverage gap: 0/{len(observations)} replies in guarded window", flush=True)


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
            or "[P5] Verified Docker management interfaces down" not in console
            or "[P5] Installed ground-address fallback guard" not in console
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
    teardown = [json.loads(line) for line in (data / "handover_teardown.jsonl").read_text().splitlines()]
    if [row["tick"] for row in teardown] != [row["tick"] for row in qdiscs]:
        raise RuntimeError(f"Incomplete topology-event audit: {attempt}")
    complete = {"attempt": identifier, "elapsed_s": round(time.monotonic() - start, 2),
                "steady_counts": counts["steady"]}
    staged = trial / ".complete.json"
    staged.write_text(json.dumps(complete, indent=2) + "\n")
    staged.replace(trial / "complete.json")
    print(f"Completed {trial.name} in {complete['elapsed_s']} s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "runs/priority5-verified")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--gap-only", action="store_true", help="Run and validate the 66-node controls")
    parser.add_argument("--after-lock", type=Path, help="Wait for another batch to release its lock")
    args = parser.parse_args()
    plan = json.loads((ROOT / "simulation_paper.json").read_text())
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with ExitStack() as resources:
        if args.after_lock:
            predecessor = resources.enter_context(args.after_lock.open("r"))
            print(f"Waiting for {args.after_lock}", flush=True)
            fcntl.flock(predecessor, fcntl.LOCK_EX)
        lock = resources.enter_context((root / ".lock").open("w"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not (args.pilot or args.gap_only):
            validate_gap_control(root, plan["base_seed"] + 1)
        for grid in plan["constellations"]:
            side = int(grid["size"].split("x")[0])
            if args.gap_only and side != 8:
                continue
            if args.pilot and side not in (5, 8, 10):
                continue
            reps = 1 if args.pilot or args.gap_only else plan["reps"]
            for seed in range(plan["base_seed"] + 1, plan["base_seed"] + reps + 1):
                for mode in plan["modes"]:
                    run_trial(root, side, grid["duration"], mode, seed)
        from experiments.summarize_priority5 import summarize

        summarize(root, root / "summary")
        if args.gap_only:
            validate_gap_control(root, plan["base_seed"] + 1)
        if not (args.pilot or args.gap_only):
            from experiments.plot_results import generate_figures

            generate_figures(str(root / "summary"), str(root / "candidate_figures"))


if __name__ == "__main__":
    main()
