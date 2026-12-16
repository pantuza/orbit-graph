"""Trace submitted figure inputs and packet denominators in a run archive."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

from experiments.outage import run_outages


HANDOVER_REASONS = {"topology_change", "proactive_handover"}
FIGURES = ("handover_coverage_preserving", "handover_coverage_gap",
           "outage_ecdf", "loss_by_phase")


def run_name(nodes, mode, rep):
    side = int((nodes - 2) ** 0.5)
    return f"starlink-{side}-{side}-550-53-grid-LeastDelay-{mode}-full-{side}x{side}-r{rep}"


def verify_outages(extracted, rows):
    by_run = defaultdict(list)
    for row in rows:
        if row["outage_ms"]:
            by_run[int(row["nodes"]), row["mode"], int(row["rep"])].append(row)
    report = dict(reconstructed=0, missing=0, mismatched=0)
    for (nodes, mode, rep), expected in by_run.items():
        artifact = extracted / run_name(nodes, mode, rep)
        actual = {row["event"]: row["outage_ms"] for row in run_outages(str(artifact), mode, None)}
        for row in expected:
            value = actual.get(row["event"])
            if value is None:
                report["missing"] += 1
            elif abs(value - float(row["outage_ms"])) > 0.001:
                report["mismatched"] += 1
            else:
                report["reconstructed"] += 1
    return report


def audit(archive, figures, extracted=None):
    with tarfile.open(archive) as source:
        evidence = {}
        for entry in source:
            name = entry.name
            if entry.isfile() and (
                "/scale_results_paper/" in name
                or re.search(r"/ping-\d+-\d+_\w+\.txt$", name)
                or name.startswith("orbit-graph/paper/figures/")
            ):
                evidence[name] = source.extractfile(entry).read()

        def rows(filename):
            path = f"orbit-graph/scale_results_paper/{filename}.csv"
            return list(csv.DictReader(io.StringIO(evidence[path].decode())))

        classes = {(row["nodes"], row["time_index"]): row["event_type"]
                   for row in rows("event_class")}
        outage = rows("outage_raw")
        worst = {}
        for row in outage:
            event = classes.get((row["nodes"], row["time_index"]))
            if event is None or row["reason"] not in HANDOVER_REASONS or not row["outage_ms"]:
                continue
            key = (row["nodes"], row["mode"], event, row["rep"])
            if key not in worst or float(row["outage_ms"]) > float(worst[key]["outage_ms"]):
                worst[key] = row

        counts = Counter((nodes, mode, event) for nodes, mode, event, _ in worst)
        missing = []
        for nodes, event in sorted({(n, event) for (n, _), event in classes.items()}):
            for mode in ("ospf", "sdn"):
                for rep in range(1, 11):
                    if (nodes, mode, event, str(rep)) not in worst:
                        missing.append({"nodes": int(nodes), "mode": mode,
                                        "event": event, "rep": rep})

        packet_counts = defaultdict(Counter)
        unavailable = []
        no_summary = Counter()
        mismatches = []
        for row in rows("ping_raw"):
            nodes, rep = int(row["nodes"]), int(row["rep"])
            run = run_name(nodes, row["mode"], rep)
            path = f"orbit-graph/{run}/ping-{nodes-1}-{nodes}_{row['time_tag']}.txt"
            try:
                content = evidence[path].decode(errors="replace")
            except KeyError:
                unavailable.append(path)
                no_summary[row["mode"], row["phase"], "missing_file"] += 1
                continue
            match = re.search(r"(\d+) packets transmitted,\s*(\d+) (?:packets )?received", content)
            if not match:
                unavailable.append(path)
                reason = "unreachable" if "unreachable" in content.lower() else "missing_summary"
                no_summary[row["mode"], row["phase"], reason] += 1
                continue
            sent, received = map(int, match.groups())
            if sent and abs(100 * (sent - received) / sent - float(row["loss_pct"])) > 0.1:
                mismatches.append(path)
            packet_counts[row["mode"], row["phase"]].update(
                runs=1, transmitted=sent, received=received)

        hashes = {}
        for stem in FIGURES:
            name = f"{stem}.png"
            archived = evidence[f"orbit-graph/paper/figures/{name}"]
            local = (figures / name).read_bytes()
            hashes[name] = {"identical": archived == local,
                            "archive_sha256": hashlib.sha256(archived).hexdigest()}

        report = {
            "figure_matches": hashes,
            "outage_counts": [dict(nodes=int(n), mode=m, event=e, runs=count)
                              for (n, m, e), count in sorted(counts.items())],
            "missing_outage_samples": missing,
            "phase_packet_counts": [dict(mode=m, phase=p, **counts)
                                    for (m, p), counts in sorted(packet_counts.items())],
            "unavailable_ping_files": unavailable,
            "ping_without_packet_summary": [dict(mode=m, phase=p, reason=r, runs=count)
                                            for (m, p, r), count in sorted(no_summary.items())],
            "ping_loss_mismatches": mismatches,
        }
        if extracted:
            report["outage_reconstruction"] = verify_outages(extracted, outage)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--figures", type=Path, default=Path("paper/figures"))
    parser.add_argument("--extracted", type=Path, help="Extracted archive's orbit-graph directory")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(audit(args.archive, args.figures, args.extracted), indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
