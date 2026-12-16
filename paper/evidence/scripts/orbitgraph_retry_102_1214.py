import os
from pathlib import Path
import subprocess
import sys
import time

root = Path.cwd()
gap = root / "starlink-8-8-550-53-grid-LeastDelay-p1-orb-66-expiry"
while not (gap / "handover_ping_counts.json").is_file():
    time.sleep(3)
while subprocess.check_output(
    ["docker", "ps", "-a", "--filter", "name=ovs_container", "-q"], text=True
).strip():
    time.sleep(3)

suffix = "p1-orb-102-baseline-unbound"
artifact = root / f"starlink-10-10-550-53-grid-LeastDelay-{suffix}"
if artifact.exists():
    raise RuntimeError(f"Would reuse artifacts in {artifact}")
log = Path("/tmp") / f"orbitgraph-{suffix}.log"
config = {**os.environ, "ORBITGRAPH_HANDOVER_PILOT": "baseline",
          "ORBITGRAPH_HANDOVER_TICK": "45", "PYTHONUNBUFFERED": "1"}
with log.open("w") as fh:
    trial = subprocess.Popen([
        sys.executable, "-m", "experiments.compare_single_run", "--mode", "sdn",
        "--profile", "full", "--orbits", "10", "--sats", "10", "--duration", "62",
        "--seed", "1000", "--suffix", suffix,
    ], env=config, stdout=fh, stderr=subprocess.STDOUT)
    observer = None
    try:
        while trial.poll() is None:
            if observer is None and (artifact / "sdn_metrics/snapshot_1_init.json").exists():
                observer = subprocess.Popen([
                    sys.executable, "/tmp/orbitgraph_observe_1214.py",
                    str(artifact), "27", "42", "101", "102",
                ])
            time.sleep(2)
    finally:
        if observer is not None:
            observer.wait(timeout=45)
    if trial.returncode or not (artifact / "handover_ping_counts.json").exists():
        raise RuntimeError(f"Pilot failed or emitted no packet counts: {log}")
print(f"Finished {suffix}: {log}")
