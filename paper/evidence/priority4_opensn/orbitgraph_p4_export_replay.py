from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path.cwd()))
from starrynet.sdn_routing.routing import compute_fib
from starrynet.sdn_routing.topology import graph_from_matrix, load_delay_matrix

run = Path("starlink-5-5-550-53-grid-LeastDelay-p1-orb-27-expiry")
before, after = [load_delay_matrix(str(run / "delay" / (str(tick) + ".txt")))
                 for tick in (52, 53)]
def edges(matrix):
    return {(a, b): float(weight) for a, neighbors in graph_from_matrix(matrix).items()
            for b, weight in neighbors if a < b}

old_edges, new_edges = edges(before), edges(after)
assert old_edges.keys() - new_edges.keys() == {(13, 27)}
assert new_edges.keys() - old_edges.keys() == {(7, 27)}
links = []
hop = {}
for i, (a, b) in enumerate(sorted(old_edges.keys() | new_edges.keys()), 1):
    name = "og" + str(i)
    ips = ["10.20.{}.1".format(i), "10.20.{}.2".format(i)]
    delay = old_edges[(a, b)] if (a, b) in old_edges else new_edges[(a, b)]
    links.append(dict(a=a, b=b, name=name, ips=ips, delay_us=round(1000*delay),
                      old=(a,b) in old_edges, new=(a,b) in new_edges))
    hop[a,b] = (ips[1], name)
    hop[b,a] = (ips[0], name)

def routes(fib, earlier=None):
    output = {}
    for a, table in fib.items():
        lines = []
        for dest, nh in sorted(table.items()):
            if earlier is not None and earlier[a].get(dest) == nh:
                continue
            ip, name = hop[a, nh]
            lines.append("route replace 172.30.0.{}/32 via {} dev {}".format(dest, ip, name))
        output[a] = "\n".join(lines) + "\n" if lines else ""
    return output

initial, final = [compute_fib(graph_from_matrix(matrix), len(matrix))
                  for matrix in (before, after)]
sample = json.loads((run / "handover_pilot.jsonl").read_text())
overlap = sample["outgoing"][0]["expiry_tick"] - sample["tick"]
out = Path("/tmp/orbitgraph-p4-replay")
out.mkdir(exist_ok=True)
(out/"plan.json").write_text(json.dumps(dict(links=links, initial=routes(initial),
                                            delta=routes(final, initial), overlap=overlap)))
print("links", len(links), "changed routes", sum(len(v.splitlines()) for v in routes(final, initial).values()), "overlap", overlap)
