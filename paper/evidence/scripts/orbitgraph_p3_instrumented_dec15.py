import os
from pathlib import Path
import subprocess
import sys
import time

first = Path("starlink-12-12-550-53-grid-LeastDelay-p3-146-expiry")
deadline = time.monotonic() + 900
while not (first / "handover_ping_counts.json").exists():
    if time.monotonic() > deadline:
        raise RuntimeError("Initial 146-node trial did not finish within 15 minutes")
    time.sleep(5)

for side, duration, tick, seed in [(10, 160, 45, 1000), (12, 125, 18, 1001)]:
    nodes = side * side + 2
    suffix = f"p3-{nodes}-{seed}-instrumented"
    out = Path(f"starlink-{side}-{side}-550-53-grid-LeastDelay-{suffix}")
    containers = subprocess.check_output(
        ["docker", "ps", "-a", "-q", "--filter", "name=ovs_container"], text=True)
    if containers.strip() or out.exists():
        raise RuntimeError("Existing emulation or reused trial directory")
    env = dict(os.environ, ORBITGRAPH_HANDOVER_PILOT="expiry",
               ORBITGRAPH_HANDOVER_TICK=str(tick), ORBITGRAPH_HANDOVER_ISOLATE_PROBE="1",
               ORBITGRAPH_HANDOVER_STOP_AFTER_TARGET="1", PYTHONUNBUFFERED="1",
               SDN_PROACTIVE_HANDOVER="1", SDN_FULL_REINSTALL="0")
    print(f"Starting {suffix}", flush=True)
    with (Path("/tmp") / f"orbitgraph-{suffix}.log").open("w") as log:
        subprocess.run([
            sys.executable, "-m", "experiments.compare_single_run", "--profile", "full",
            "--mode", "sdn", "--orbits", str(side), "--sats", str(side),
            "--duration", str(duration), "--seed", str(seed), "--suffix", suffix,
        ], stdout=log, stderr=subprocess.STDOUT, env=env, check=True)
    if not (out / "handover_pilot.jsonl").exists():
        raise RuntimeError(f"No target handover measurement for {suffix}")
    print(f"Finished {suffix}", flush=True)
