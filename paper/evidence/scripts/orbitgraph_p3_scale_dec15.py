import csv
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path.cwd()))
from starrynet.sdn_routing.routing import compute_fib, dijkstra
from starrynet.sdn_routing.topology import graph_from_matrix, load_delay_matrix


def pair(side):
    satellites = side * side
    matrix = np.zeros((satellites + 2, satellites + 2))
    for row in range(side):
        for col in range(side):
            node = row * side + col
            for neighbor, delay in [
                (row * side + (col + 1) % side, 3 + ((row + col) % 7) / 10),
                (((row + 1) % side) * side + col, 4 + ((row + 2*col) % 5) / 10),
            ]:
                matrix[node, neighbor] = matrix[neighbor, node] = delay
    matrix[0, satellites] = matrix[satellites, 0] = 5
    other = side * (side // 2) + side // 2
    matrix[other, satellites + 1] = matrix[satellites + 1, other] = 5
    after = matrix.copy()
    after[0, satellites] = after[satellites, 0] = 0
    after[1, satellites] = after[satellites, 1] = 5
    return matrix, after


def snapshot(matrix):
    start = perf_counter()
    graph = graph_from_matrix(matrix)
    built = perf_counter()
    fib = compute_fib(graph, len(matrix))
    return graph, fib, 1000 * (built - start), 1000 * (perf_counter() - built)


def measure(label, before, after, repeat):
    graph, old, _, _ = snapshot(before)
    _, new, build_ms, fib_ms = snapshot(after)
    writes = deletions = wire_bytes = recipients = 0
    start = perf_counter()
    for node, routes in new.items():
        previous = old[node]
        changed = {dest: hop for dest, hop in routes.items() if previous.get(dest) != hop}
        removed = sorted(previous.keys() - routes.keys())
        if changed or removed:
            recipients += 1
            writes += len(changed)
            deletions += len(removed)
            wire_bytes += len(json.dumps({"node": node, "replace": changed, "delete": removed},
                                        separators=(",", ":")).encode("ascii"))
    delta_ms = 1000 * (perf_counter() - start)
    same_contacts = np.array_equal(before[-1] > 0, after[-1] > 0)
    controller = len(before) if same_contacts else len(before) - 1
    distance, _ = dijkstra(graph, controller)
    return {"topology": label, "repeat": repeat, "nodes": len(before),
            "graph_ms": round(build_ms, 3), "fib_ms": round(fib_ms, 3),
            "delta_and_encode_ms": round(delta_ms, 3),
            "fib_entries": sum(map(len, new.values())), "changed_next_hops": writes,
            "removed_destinations": deletions, "recipients": recipients,
            "illustrative_json_bytes": wire_bytes, "controller_ground_node": controller,
            "old_graph_reachable_nodes": len(distance),
            "max_old_graph_propagation_ms": round(max(distance.values()), 2)}


root = Path("starlink-10-10-550-53-grid-LeastDelay-p2-102-1000-proactive-delta/delay")
cases = [("orbital_swap", load_delay_matrix(str(root / "44.txt")),
          load_delay_matrix(str(root / "45.txt")))]
large = Path("starlink-12-12-550-53-grid-LeastDelay-p3-146-expiry/delay")
cases.append(("orbital_swap", load_delay_matrix(str(large / "17.txt")),
              load_delay_matrix(str(large / "18.txt"))))
cases.extend(("synthetic_torus", *pair(side)) for side in [10, 16, 24, 32])
rows = [measure(label, before, after, run)
        for label, before, after in cases for run in range(1, 4)]
with Path("scale_results_paper/priority3_offline_scale.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
for row in rows:
    print(json.dumps(row))
