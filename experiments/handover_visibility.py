"""Measure pre-antenna-cap visibility for scheduled ground-link swaps."""

import argparse
import csv
import json
import os
from pathlib import Path

from starrynet.sn_observer import Observer


def measure(artifact, satellites, ground_stations, duration):
    visibility = {
        (tick, ground): set(visible)
        for tick, ground, visible in json.loads(
            (artifact / "gsl_visibility.json").read_text())
    }
    previous = {}
    for tick in range(1, duration):
        with (artifact / "delay" / f"{tick}.txt").open() as fh:
            matrix = list(csv.reader(fh))
        selected = {
            ground: {sat for sat in range(1, satellites + 1)
                     if float(matrix[ground - 1][sat - 1]) > 0}
            for ground in range(satellites + 1, satellites + ground_stations + 1)
        }
        for ground, active in selected.items():
            if ground not in previous or active == previous[ground]:
                continue
            for old in sorted(previous[ground] - active):
                expiry = tick
                while old in visibility.get((expiry, ground), ()):
                    expiry += 1
                for new in sorted(active - previous[ground]) or [None]:
                    start = tick
                    end = tick
                    if new:
                        while {old, new} <= visibility.get((start - 1, ground), set()):
                            start -= 1
                        while {old, new} <= visibility.get((end, ground), set()):
                            end += 1
                    yield {
                        "tick": tick, "ground": ground, "outgoing": old, "incoming": new,
                        "event": "swap" if new else "coverage_gap" if not active else "drop",
                        "overlap_s": end - start,
                        "overlap_left_censored": start == 1,
                        "overlap_right_censored": end > duration,
                        "remaining_at_swap_s": expiry - tick,
                        "expiry_right_censored": expiry > duration,
                    }
        previous = selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument("--grid", type=int, required=True)
    parser.add_argument("--duration", type=int, required=True)
    args = parser.parse_args()
    config = json.loads(Path("config_sdn.json").read_text())
    ground = [[50.110924, 8.682127], [46.635700, 14.311817]]
    target = args.output.resolve()
    if target.exists():
        parser.error("output directory must be new")
    os.environ["ORBITGRAPH_HANDOVER_PILOT"] = "baseline"
    observer = Observer(
        target.name, str(target.parent), config["Inclination"], config["Altitude (km)"],
        args.grid, args.grid, args.duration, config["antenna number"], ground,
        config["antenna_inclination_angle"], "SDN", 1, [],
    )
    observer.calculate_delay()
    rows = list(measure(target, args.grid ** 2, len(ground), args.duration))
    if rows:
        with (target / "visibility_summary.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
