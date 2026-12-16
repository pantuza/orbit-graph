import argparse
from pathlib import Path
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("artifact", type=Path)
parser.add_argument("nodes", type=int, nargs="+")
args = parser.parse_args()
if 102 in args.nodes:
    sys.path.insert(0, str(Path.cwd()))
    from starrynet.sdn_routing.routing import _path_from_parent, dijkstra
    from starrynet.sdn_routing.topology import load_graph

    sampled = set(args.nodes)
    for tick in (44, 45):
        graph = load_graph(str(args.artifact / "delay"), tick)
        for source, destination in ((101, 102), (102, 101)):
            sampled.update(_path_from_parent(dijkstra(graph, source)[1], destination))
    args.nodes = sorted(sampled)
output = args.artifact / "pilot_observations"
output.mkdir(exist_ok=True)
captures = []


def snapshot(label):
    path = output / f"{label}.txt"
    with path.open("w") as fh:
        print(time.time(), file=fh, flush=True)
        for node in args.nodes:
            print(f"Node {node}", file=fh, flush=True)
            subprocess.run(
                ["docker", "exec", f"ovs_container_{node}", "sh", "-c",
                 "ip -4 route show; tc -s qdisc show"],
                stdout=fh, stderr=subprocess.STDOUT, timeout=20,
            )


try:
    for node in args.nodes:
        container = f"ovs_container_{node}"
        for name, command in [
            ("icmp", ["tcpdump", "-i", "any", "-n", "-l", "-tt", "-v", "icmp"]),
            ("routes", ["ip", "-ts", "monitor", "route"]),
        ]:
            path = output / f"{node}-{name}.txt"
            with path.open("w") as fh:
                captures.append(subprocess.Popen(
                    ["docker", "exec", container, *command],
                    stdout=fh, stderr=subprocess.STDOUT,
                ))
    snapshot("initial")
    seen = set()
    while any(process.poll() is None for process in captures):
        for path in sorted((args.artifact / "sdn_metrics").glob("snapshot_*.json")):
            if path.name in seen:
                continue
            seen.add(path.name)
            if ("handover" in path.name or "damage_recovery" in path.name
                    or "topology_change" in path.name):
                snapshot(path.stem)
        time.sleep(2)
finally:
    for process in captures:
        if process.poll() is None:
            process.terminate()
