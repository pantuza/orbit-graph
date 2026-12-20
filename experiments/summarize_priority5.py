"""Collect validated Priority 5 trials without imputing missing ping counts."""

import argparse
import csv
from itertools import groupby
import json
from pathlib import Path
import re

from experiments.classify_events import classify_tick
from experiments.compare_batch import (
    CONTROL_RAW_FIELDS, OUTAGE_RAW_FIELDS, PING_RAW_FIELDS,
    _collect_control, _collect_outage, _collect_ping,
    _summarize_control_by_reason, _summarize_outage, _summarize_ping_by_phase,
)
from experiments.outage import parse_probe


def save(path, fields, records):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def summarize(root, output):
    output.mkdir(parents=True, exist_ok=True)
    base_seed = json.loads(Path("simulation_paper.json").read_text())["base_seed"]
    pings, control, outages, windows, inventory = [], [], [], [], []
    classes = {}
    for marker in sorted(root.glob("*/complete.json")):
        completion = json.loads(marker.read_text())
        grid, mode, seed_text = marker.parent.name.split("-")
        side, seed = int(grid.split("x")[0]), int(seed_text)
        nodes, rep = side * side + 2, seed - base_seed
        trial = marker.parent / completion["attempt"]
        artifact = trial / "artifacts"
        console = (trial / "console.log").read_text()
        tags = dict(re.findall(r"^BATCH_(\w+)=(.+)$", console, re.M))
        pair = tags["PING_PAIR"]
        gs1, gs2 = map(int, pair.split("-"))
        counts = json.loads((artifact / "handover_ping_counts.json").read_text())
        for row in _collect_ping(str(artifact), mode, "full", rep, seed, nodes,
                                 int(tags["HANDOVER_TIME"]), int(tags["STEADY_TIME"])):
            packet = counts[row["phase"]]
            sent = packet["transmitted"]
            text = (artifact / f"ping-{pair}_{row['time_tag']}.txt").read_text()
            row.update(packet, probe_status=("counted" if sent is not None else
                                             "unreachable" if re.search(r"unreachable|no route to host", text, re.I)
                                             else "missing_count"))
            if not sent:
                row["loss_pct"] = None
            else:
                row["loss_pct"] = 100 * packet["lost"] / sent
            pings.append(row)
        control.extend(_collect_control(str(artifact), mode, "full", rep, seed, nodes))
        outages.extend(_collect_outage(str(artifact), mode, "full", rep, seed, nodes, pair))
        captures = {10: parse_probe(str(artifact / f"outage-{pair}.txt")),
                    50: parse_probe(str(artifact / f"pilot-probe-{pair}-50hz.txt"))}
        events = [json.loads(line) for line in (artifact / "handover_pilot.jsonl").read_text().splitlines()]
        for event in events:
            tick = event["tick"]
            event_class = classify_tick(str(artifact), tick, gs1, gs2)
            key = (nodes, tick)
            if classes.setdefault(key, event_class) != event_class:
                raise ValueError(f"Inconsistent event class at {key}")
            anchor = event["event_start"] + event["epoch_offset"]
            for hz, samples in captures.items():
                for name, low, high in (("before", anchor - 2, anchor),
                                        ("event_entry", anchor, anchor + 2),
                                        ("after_entry", anchor + 2, anchor + 4)):
                    observations = [ok for ts, ok in samples if low <= ts < high]
                    longest = max((sum(1 for _ in group) for ok, group in
                                   groupby(observations) if not ok), default=0)
                    windows.append({"nodes": nodes, "mode": mode, "seed": seed, "tick": tick,
                                    "event_type": event_class, "hz": hz, "window": name,
                                    "observed_sequences": len(observations),
                                    "replies": sum(observations), "longest_miss_run": longest})
        inventory.append(dict(nodes=nodes, mode=mode, seed=seed, rep=rep,
                              events=len(events), elapsed_s=completion["elapsed_s"]))

    save(output / "ping_raw.csv", PING_RAW_FIELDS + ["transmitted", "received", "lost", "probe_status"], pings)
    save(output / "control_raw.csv", CONTROL_RAW_FIELDS, control)
    save(output / "outage_raw.csv", OUTAGE_RAW_FIELDS, outages)
    save(output / "event_class.csv", ["nodes", "time_index", "event_type"],
         [dict(nodes=n, time_index=t, event_type=e) for (n, t), e in sorted(classes.items())])
    save(output / "probe_windows.csv", ["nodes", "mode", "seed", "tick", "event_type", "hz", "window",
                                       "observed_sequences", "replies", "longest_miss_run"], windows)
    save(output / "run_inventory.csv", ["nodes", "mode", "seed", "rep", "events", "elapsed_s"], inventory)
    for filename, rows in (
        ("ping_summary_by_phase.csv", _summarize_ping_by_phase(pings)),
        ("control_summary_by_reason.csv", _summarize_control_by_reason(control)),
        ("outage_summary.csv", _summarize_outage(outages)),
    ):
        if rows:
            save(output / filename, list(rows[0]), rows)
    print(f"Summarized {len(inventory)} validated trials in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summarize(args.runs, args.output)
