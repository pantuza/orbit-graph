import csv
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
from statistics import median, quantiles
import sys

sys.path.insert(0, str(Path.cwd()))
from experiments.outage import parse_probe

rows = []
fingerprints = {}
for directory in sorted(Path.cwd().glob("starlink-*-p2-*")):
    record = directory / "handover_pilot.jsonl"
    phase_counts = directory / "handover_ping_counts.json"
    if not record.exists() or not phase_counts.exists():
        continue
    match = re.search(r"-p2-(\d+)-(\d+)-(.+)$", directory.name)
    nodes, seed, variant = match.groups()
    event, = map(json.loads, record.read_text().splitlines())
    expiry, = event["outgoing"]
    signature = tuple(sha256((directory / rel).read_bytes()).hexdigest() for rel in (
        "Topo_leo_change.txt", "damage_list.txt", "gsl_visibility.json",
        f"delay/{event['tick'] - 1}.txt", f"delay/{event['tick']}.txt",
    ))
    if fingerprints.setdefault((nodes, seed), signature) != signature:
        raise RuntimeError(f"Matched input mismatch: {directory.name}")
    if expiry["right_censored"] or expiry.get("exit_status") != 0:
        raise RuntimeError(f"Invalid expiry in {directory.name}")
    proactive = variant.startswith("proactive")
    if proactive != event["proactive"]:
        raise RuntimeError(f"Routing mode mismatch in {directory.name}")
    reason = "proactive_handover" if proactive else "topology_change"
    snapshot = directory / "sdn_metrics" / f"snapshot_{event['tick']}_{reason}.json"
    stats = json.loads(snapshot.read_text())
    if stats["failed"] or (variant.endswith("full") and stats["installed"] < stats["fib_entries"]):
        raise RuntimeError(f"Unexpected installation in {directory.name}: {stats}")
    offset = event["epoch_offset"]
    switch = event["event_start"] + offset
    deadline = expiry["deadline"] + offset
    down = expiry["expiry_command_end"] + offset
    route_end = stats["wall_end"]
    for hz, glob in [(10, "outage-*.txt"), (50, "pilot-probe-*.txt")]:
        probe, = directory.glob(glob)
        samples = parse_probe(str(probe))
        if not samples or samples[0][0] > switch - 2 or samples[-1][0] < max(down, route_end) + 3:
            raise RuntimeError(f"Truncated probe: {probe}")
        latency = []
        for line in probe.read_text().splitlines():
            hit = re.search(r"^\[(\d+\.\d+)\].*bytes from.*time=([\d.]+)\s*ms", line)
            if hit:
                reply, rtt = map(float, hit.groups())
                latency.append((reply - rtt / 1000, rtt))
        for window, lo, hi in [
            ("installation", stats["wall_start"], route_end),
            ("around_expiry", down - 0.2, max(down, route_end) + 2),
            ("whole_handover", switch, max(down, route_end) + 2),
        ]:
            selected = [(ts, ok) for ts, ok in samples if lo <= ts < hi]
            sustained = []
            for status, members in groupby(selected, key=lambda item: item[1]):
                group = list(members)
                if not status and len(group) >= 3:
                    sustained.append(group[-1][0] - group[0][0])
            rtts = [rtt for ts, rtt in latency if lo <= ts < hi]
            rows.append({
                "nodes": nodes, "seed": seed, "variant": variant, "tick": event["tick"],
                "probe_hz": hz, "window": window, "observed": len(selected),
                "replies": sum(ok for _, ok in selected), "sustained_bursts": len(sustained),
                "longest_sustained_miss_span_ms": round(1000 * max(sustained, default=0), 2),
                "rtt_median_ms": round(median(rtts), 2) if rtts else "",
                "rtt_p95_ms": round(quantiles(rtts, n=20, method="inclusive")[18], 2)
                if len(rtts) > 1 else "",
                "compute_ms": stats["compute_ms"], "install_ms": stats["install_ms"],
                "installed": stats["installed"], "deleted": stats["deleted"],
                "deadline_margin_s": round(deadline - route_end, 3),
                "expiry_command_lag_ms": round(1000 * (down - deadline), 2),
            })
if rows:
    with Path("scale_results_paper/priority2_ablation_orbstack.csv").open("w") as fh:
        writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
for row in rows:
    if row["probe_hz"] == 50 and row["window"] == "around_expiry":
        print(json.dumps(row))
