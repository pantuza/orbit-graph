import argparse
import csv
from itertools import groupby
import json
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from experiments.outage import parse_probe


def counts(samples, start, end):
    window = [(ts, replied) for ts, replied in samples if start <= ts < end]
    received = sum(replied for _, replied in window)
    bursts = [list(burst) for replied, burst in groupby(window, key=lambda row: row[1])
              if not replied]
    longest = max(bursts, key=len, default=[])
    gaps = [current[0] - previous[0] for previous, current in zip(window, window[1:])
            if current[0] > previous[0]]
    return {"observed_tx": len(window), "replies": received,
            "no_reply": len(window) - received,
            "longest_miss_run": len(longest),
            "longest_miss_span_ms": round(1000 * (longest[-1][0] - longest[0][0]), 1)
            if longest else 0,
            "median_spacing_ms": round(1000 * median(gaps), 1) if gaps else None}


def forwarding(path, start, end):
    """Flag request/reply observations that return to a sampled node."""
    if not path.exists():
        return None
    timestamps = {}
    burst = {}
    gateway_echo = 0
    for line in path.read_text().splitlines():
        header = re.match(r"^(\d+\.\d+) IP .*ttl (\d+),.* id (\d+),", line)
        if header:
            timestamps = [float(header[1]), int(header[2]), int(header[3])]
            continue
        packet = re.search(r"ICMP echo (request|reply), id (\d+), seq (\d+),", line)
        if packet and timestamps and start <= timestamps[0] <= end:
            burst.setdefault((*packet.groups(), timestamps[2]), set()).add(timestamps[1])
            src = re.match(r"^\s*9\.(\d+)\.(\d+)\.1 > ", line)
            if src and src[1] == src[2] and packet[1] == "request":
                gateway_echo += 1
    return {"unique_echo_packets": len(burst),
            "gateway_sourced_requests": gateway_echo,
            "repeat_ttl_candidates": [
                [direction, echo_id, seq, ip_id, sorted(ttls)]
                for (direction, echo_id, seq, ip_id), ttls in burst.items()
                if max(ttls) - min(ttls) > 1
            ][:10]}


parser = argparse.ArgumentParser()
parser.add_argument("--csv", type=Path)
args = parser.parse_args()
table = []
for artifact in sorted(Path.cwd().glob("starlink-*-p1-orb-*")):
    pilot = artifact / "handover_pilot.jsonl"
    if not pilot.exists():
        continue
    row = json.loads(pilot.read_text().splitlines()[-1])
    offset = row["epoch_offset"]
    event, install_start, installed = [
        row[k] + offset for k in ("event_start", "install_start", "install_end")]
    actual = next((x["expiry_command_end"] + offset for x in row["outgoing"]
                   if "expiry_command_end" in x), None)
    phases_path = artifact / "handover_ping_counts.json"
    phases = json.loads(phases_path.read_text()) if phases_path.exists() else None
    install_ms = json.loads(
        (artifact / f"sdn_metrics/snapshot_{row['tick']}_proactive_handover.json").read_text()
    )["install_ms"]
    summary = {
        "run": artifact.name, "tick": row["tick"], "install_ms": install_ms,
        "deadline_margins_s": [round(x["deadline_margin_s"], 3)
                               for x in row["outgoing"] if "deadline_margin_s" in x],
        "expiry_lag_ms": [round(1000 * (x["expiry_command_end"] - x["deadline"]), 1)
                           for x in row["outgoing"] if "expiry_command_end" in x],
        "expiry_start_lag_ms": [round(1000 * (x["expiry_command_start"] - x["deadline"]), 1)
                                 for x in row["outgoing"] if "expiry_command_start" in x],
        "expiry_status": [x["exit_status"] for x in row["outgoing"] if "exit_status" in x],
        "scheduled_ping_counts": phases,
    }
    for name, pattern in (("10hz", "outage-*.txt"), ("50hz", "pilot-probe-*.txt")):
        paths = list(artifact.glob(pattern))
        if not paths:
            continue
        samples = parse_probe(str(paths[0]))
        summary[name] = {
            "before": counts(samples, event - 2, event),
            "install": counts(samples, install_start, installed),
            "handover": counts(samples, event - 1, installed + 2),
        }
        if actual is not None:
            summary[name]["expiry"] = counts(samples, actual - 0.2, actual + 2)
        if name == "50hz" and artifact.name.endswith("102-baseline"):
            summary[name]["valid"] = False
            summary[name]["reason"] = "Bound-source probe failed before handover"
    for rate in ("10hz", "50hz"):
        probe = summary.get(rate, {})
        for phase in ("before", "install", "handover", "expiry"):
            if phase in probe:
                contaminated = artifact.name.endswith("66-expiry") and phase == "handover"
                table.append({
                    "run": artifact.name, "tick": row["tick"], "probe": rate,
                    "window": phase, "valid": probe.get("valid", True) and not contaminated,
                    "qualification": "Docker gateway forwarded probes before the window ended"
                    if contaminated else probe.get("reason", ""),
                    "install_ms": install_ms,
                    "deadline_margin_s": next(iter(summary["deadline_margins_s"]), None),
                    "expiry_command_start_lag_ms": next(iter(summary["expiry_start_lag_ms"]), None),
                    "expiry_command_end_lag_ms": next(iter(summary["expiry_lag_ms"]), None),
                    **probe[phase],
                })
    summary["forwarding_trace"] = {
        path.stem: forwarding(path, event - 1, installed + 2)
        for path in sorted((artifact / "pilot_observations").glob("*-icmp.txt"))
    }
    if actual is not None:
        summary["expiry_trace"] = {
            path.stem: forwarding(path, actual - 0.2, actual + 2)
            for path in sorted((artifact / "pilot_observations").glob("*-icmp.txt"))
        }
    print(json.dumps(summary))
if args.csv and table:
    with args.csv.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=table[0].keys())
        writer.writeheader()
        writer.writerows(table)
