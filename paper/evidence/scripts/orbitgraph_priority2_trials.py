import os
from pathlib import Path
import subprocess
import sys

variants = [("proactive-delta", "1", "0"),
            ("reactive-delta", "0", "0"), ("proactive-full", "1", "1")]

for side, duration, tick, seed in [(10, 160, 45, 1000), (5, 165, 53, 1000),
                                    (10, 160, 45, 1001), (5, 165, 53, 1001)]:
    for variant, proactive, full in variants:
        suffix = f"p2-{side**2+2}-{seed}-{variant}"
        artifact = Path(f"starlink-{side}-{side}-550-53-grid-LeastDelay-{suffix}")
        if artifact.exists():
            raise RuntimeError(f"Existing trial artifacts: {artifact}")
        existing = subprocess.check_output(
            ["docker", "ps", "-a", "-q", "--filter", "name=ovs_container"], text=True)
        if existing.strip():
            raise RuntimeError("Existing emulation containers are present")
        env = dict(os.environ, PYTHONUNBUFFERED="1",
                   ORBITGRAPH_HANDOVER_PILOT="expiry",
                   ORBITGRAPH_HANDOVER_TICK=str(tick),
                   ORBITGRAPH_HANDOVER_ISOLATE_PROBE="1",
                   ORBITGRAPH_HANDOVER_STOP_AFTER_TARGET="1",
                   SDN_PROACTIVE_HANDOVER=proactive, SDN_FULL_REINSTALL=full)
        log = Path("/tmp") / f"orbitgraph-{suffix}.log"
        print(f"Starting {suffix}", flush=True)
        with log.open("w") as out:
            subprocess.run([
                sys.executable, "-m", "experiments.compare_single_run",
                "--profile", "full", "--mode", "sdn", "--orbits", str(side),
                "--sats", str(side), "--duration", str(duration), "--seed",
                str(seed), "--suffix", suffix,
            ], stdout=out, stderr=subprocess.STDOUT, env=env, check=True)
        if not (artifact / "handover_pilot.jsonl").exists() or not list(
                artifact.glob("pilot-probe-*.txt")):
            raise RuntimeError(f"Missing target measurements: {log}")
        print(f"Finished {suffix}", flush=True)
