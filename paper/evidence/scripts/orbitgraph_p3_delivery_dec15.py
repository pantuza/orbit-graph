import csv
from pathlib import Path

root = Path("scale_results_paper")
with (root / "priority3_offline_scale.csv").open() as stream:
    sizes = {int(r["nodes"]): r for r in csv.DictReader(stream) if r["topology"] == "orbital_swap"}
with (root / "priority2_ablation_orbstack.csv").open() as stream:
    installs = [r for r in csv.DictReader(stream) if r["nodes"] == "102"
                and r["variant"] == "proactive-delta" and r["probe_hz"] == "50"
                and r["window"] == "installation"]
local = {102: [108 - float(r["deadline_margin_s"]) for r in installs], 146: []}
with (root / "priority3_emulation.csv").open() as stream:
    for row in csv.DictReader(stream):
        if row["probe_hz"] == "50" and row["window"] == "install":
            local[int(row["nodes"])].append(float(row["overlap_s"]) - float(row["deadline_margin_s"]))
rows = []
for n, overlap, short in [(102, 108, 15), (146, 98, 20)]:
    size = sizes[n]
    if int(size["old_graph_reachable_nodes"]) != n:
        raise RuntimeError(f"Unreachable control destinations in the {n}-node graph")
    local_s = max(local[n])
    rtt_s = 2 * float(size["max_old_graph_propagation_ms"]) / 1000
    for goodput in [64000, 256000, 1000000]:
        for payload_multiple in [1, 2, 4]:
            byte_count = int(size["illustrative_json_bytes"]) * payload_multiple
            transfer_s = 8 * byte_count / goodput
            combined_s = local_s + rtt_s + transfer_s
            rows.append({"nodes": n, "gateway_node": size["controller_ground_node"],
                         "aggregate_goodput_bps": goodput, "payload_multiple": payload_multiple,
                         "payload_bytes": byte_count, "local_elapsed_s": round(local_s, 3),
                         "modeled_old_path_rtt_s": round(rtt_s, 3), "serialization_s": round(transfer_s, 3),
                         "scenario_total_s": round(combined_s, 3),
                         "observed_overlap_s": overlap,
                         "margin_at_observed_overlap_s": round(overlap - combined_s, 3),
                         "illustrative_short_overlap_s": short,
                         "margin_at_short_overlap_s": round(short - combined_s, 3)})
with (root / "priority3_delivery_sensitivity.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
