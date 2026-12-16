import csv
from itertools import groupby
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from experiments.outage import parse_probe

directory = Path("/tmp/orbitgraph-p4-replay")
rows = []
for mode in ("proactive", "reactive"):
    if not (directory / (mode+".json")).is_file():
        continue
    info = json.loads((directory / (mode+".json")).read_text())
    epoch = info["epoch_offset"]
    assert info["down_start"] >= info["deadline"]
    for hz in (10, 50):
        samples = parse_probe(str(directory / (mode+"."+str(hz)+"hz")))
        assert samples[0][0] < info["start"] + epoch
        assert samples[-1][0] > info["down_end"] + epoch + 2
        for window, lo, hi in (
            ("install", info["install_start"]-.1, info["install_end"]+.1),
            ("expiry", info["down_start"]-.2, info["down_end"]+2),
            ("whole", info["start"], max(info["down_end"],info["install_end"])+2),
        ):
            selected = [(ts, ok) for ts, ok in samples if lo+epoch <= ts < hi+epoch]
            misses = [list(group) for ok, group in groupby(selected,lambda s:s[1]) if not ok]
            spans = [1000*(group[-1][0]-group[0][0]) for group in misses if len(group)>=3]
            rows.append(dict(mode=mode, hz=hz, window=window, observations=len(selected),
                             replies=sum(ok for _,ok in selected),
                             longest_miss_run=max(map(len,misses),default=0),
                             sustained_burst_span_ms=round(max(spans,default=0),2),
                             install_ms=round(1000*(info["install_end"]-info["install_start"]),2),
                             margin_s=round(info["deadline"]-info["install_end"],3),
                             shutdown_lag_ms=round(1000*(info["down_end"]-info["deadline"]),2)))
with (directory/"summary.csv").open("w",newline="") as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
for row in rows:
    print(row)
