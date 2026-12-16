import csv
from itertools import groupby
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from experiments.outage import parse_probe

rows = []
for artifact in sorted(Path.cwd().glob("starlink-*-p3-*")):
    if not (artifact / "handover_ping_counts.json").is_file():
        continue
    event, = map(json.loads, (artifact / "handover_pilot.jsonl").read_text().splitlines())
    expiry, = event["outgoing"]
    snapshot = json.loads((artifact / "sdn_metrics" /
                           f"snapshot_{event['tick']}_proactive_handover.json").read_text())
    assert expiry["exit_status"] == 0 and not expiry["right_censored"]
    assert snapshot["failed"] == 0
    nodes = len((artifact / "delay/1.txt").read_text().splitlines())
    expiry_wall = expiry["expiry_command_end"] + event["epoch_offset"]
    install_end = snapshot["wall_end"]
    for hz, pattern in ((10, "outage-*.txt"), (50, "pilot-probe-*.txt")):
        probe, = artifact.glob(pattern)
        samples = parse_probe(str(probe))
        if not samples or samples[-1][0] < expiry_wall + 3:
            raise RuntimeError(f"Probe capture truncated: {probe}")
        for name, lo, hi in (
            ("install", snapshot["wall_start"], install_end),
            ("expiry", expiry_wall - .2, expiry_wall + 2),
        ):
            selected = [(ts, reply) for ts, reply in samples if lo <= ts < hi]
            misses = max((len(list(g)) for ok, g in groupby(selected, lambda x: x[1])
                          if not ok), default=0)
            rows.append({"trial": artifact.name, "nodes": nodes, "tick": event["tick"],
                         "probe_hz": hz, "window": name, "probes": len(selected),
                         "replies": sum(ok for _, ok in selected), "longest_miss_run": misses,
                         "compute_ms": snapshot["compute_ms"], "install_ms": snapshot["install_ms"],
                         "prepare_ms": snapshot.get("install_prepare_ms"),
                         "plan_ms": snapshot.get("install_plan_ms"),
                         "apply_ms": snapshot.get("install_apply_ms"),
                         "writes": snapshot["installed"], "deletes": snapshot["deleted"],
                         "nodes_touched": snapshot["nodes_touched"],
                         "overlap_s": expiry["expiry_tick"]-event["tick"],
                         "deadline_margin_s": round(expiry["deadline_margin_s"], 3)})
if rows:
    with Path("scale_results_paper/priority3_emulation.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
for row in rows:
    if row["probe_hz"] == 50:
        print(json.dumps(row))
