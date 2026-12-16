import os
from pathlib import Path
import subprocess
import sys
import time

root = Path.cwd()
cases = [
    (5, 165, 53, "expiry", [7, 8, 13, 26, 27]),
    (10, 160, 45, "baseline", [27, 42, 101, 102]),
    (10, 160, 45, "expiry", [27, 42, 101, 102]),
    (8, 205, 193, "expiry", [25, 65, 66]),
]
baseline = root / "starlink-5-5-550-53-grid-LeastDelay-p1-orb-27-baseline"

while not (baseline / "handover_ping_counts.json").is_file():
    time.sleep(3)
while subprocess.check_output(
    ["docker", "ps", "-a", "--filter", "name=ovs_container", "-q"], text=True
).strip():
    time.sleep(3)

for side, duration, tick, mode, nodes in cases:
    suffix = f"p1-orb-{side ** 2 + 2}-{mode}"
    artifact = root / f"starlink-{side}-{side}-550-53-grid-LeastDelay-{suffix}"
    if artifact.exists():
        raise RuntimeError(f"Would reuse artifacts in {artifact}")
    print(f"Starting {suffix}", flush=True)
    log = Path("/tmp") / f"orbitgraph-{suffix}.log"
    config = {**os.environ, "ORBITGRAPH_HANDOVER_PILOT": mode,
              "ORBITGRAPH_HANDOVER_TICK": str(tick), "PYTHONUNBUFFERED": "1"}
    with log.open("w") as fh:
        trial = subprocess.Popen([
            sys.executable, "-m", "experiments.compare_single_run", "--mode", "sdn",
            "--profile", "full", "--orbits", str(side), "--sats", str(side),
            "--duration", str(duration), "--seed", "1000", "--suffix", suffix,
        ], env=config, stdout=fh, stderr=subprocess.STDOUT)
        observer = None
        try:
            while trial.poll() is None:
                if observer is None and (artifact / "sdn_metrics/snapshot_1_init.json").exists():
                    observer = subprocess.Popen([
                        sys.executable, str(Path(__file__).with_name("orbitgraph_observe_1214.py")),
                        str(artifact), *map(str, nodes),
                    ])
                time.sleep(2)
        finally:
            if observer is not None:
                observer.wait(timeout=45)
        if trial.returncode or not (artifact / "handover_pilot.jsonl").is_file():
            raise RuntimeError(f"Pilot failed or emitted no handover record: {log}")
    print(f"Finished {suffix}: {log}", flush=True)
