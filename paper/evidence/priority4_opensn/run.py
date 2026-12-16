import concurrent.futures
import json
import os
import signal
import subprocess
import sys
import threading
import time

mode = sys.argv[1]
plan = json.load(open("/replay/plan.json"))
pids = {}


def run(*args, **kwargs):
    return subprocess.run(args, check=True, universal_newlines=True, **kwargs)


def ns(node, *args, **kwargs):
    return run("nsenter", "-t", str(pids[node]), "-n", *args, **kwargs)


def links(action, edges):
    specs = [dict(Name=e["name"], PidA=pids[e["a"]], PidB=pids[e["b"]],
                  DelayUS=e["delay_us"], Loss=0 if e["old"] else 100)
             for e in edges]
    run("/replay/links", action, input=json.dumps(specs))
    if action == "create":
        for e in edges:
            for node, ip in zip((e["a"], e["b"]), e["ips"]):
                ns(node, "ip", "addr", "add", ip+"/30", "dev", e["name"])
                ns(node, "ip", "link", "set", e["name"], "up")


def apply(routes):
    def install(item):
        node, commands = item
        if commands:
            ns(int(node), "ip", "-batch", "-", input=commands)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(install, routes.items()))


for node in range(1, 28):
    p = subprocess.Popen(["unshare", "-n", "sleep", "1000"])
    pids[node] = p.pid
    for j in range(100):
        if p.poll() is not None:
            raise RuntimeError("network namespace creation failed")
        if os.readlink("/proc/{}/ns/net".format(p.pid)) != os.readlink("/proc/self/ns/net"):
            break
        time.sleep(.01)
    else:
        raise RuntimeError("network namespace did not become ready")
    ns(node, "ip", "link", "set", "lo", "up")
    ns(node, "ip", "addr", "add", "172.30.0.{}/32".format(node), "dev", "lo")
    forwarding = ns(node, "sysctl", "-n", "net.ipv4.ip_forward",
                    stdout=subprocess.PIPE).stdout.strip()
    if forwarding != "1":
        ns(node, "sysctl", "-w", "net.ipv4.ip_forward=1")
        assert ns(node, "sysctl", "-n", "net.ipv4.ip_forward",
                  stdout=subprocess.PIPE).stdout.strip() == "1"
links("create", [e for e in plan["links"] if e["old"]])
apply(plan["initial"])
ns(26, "ping", "-q", "-I", "172.30.0.26", "-c", "2", "-W", "2", "172.30.0.27")
o = [e for e in plan["links"] if not e["new"]]
n = [e for e in plan["links"] if not e["old"]]
clock_offset = time.time() - time.monotonic()
out = "/replay/" + mode
probes = []
with open(out+".10hz", "w") as p10, open(out+".50hz", "w") as p50:
    for interval, f in ((.1, p10), (.02, p50)):
        probes.append(subprocess.Popen(["nsenter", "-t", str(pids[26]), "-n",
                                        "ping", "-D", "-O", "-n", "-I", "172.30.0.26",
                                        "-i", str(interval), "172.30.0.27"],
                                       stdout=f, stderr=subprocess.STDOUT))
    try:
        time.sleep(3)
        start = time.monotonic()
        deadline = start + plan["overlap"]
        times = dict(start=start, deadline=deadline, epoch_offset=clock_offset)

        def expire():
            time.sleep(max(0, deadline-time.monotonic()))
            times["down_start"] = time.monotonic()
            links("down", o)
            times["down_end"] = time.monotonic()

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            expiry = executor.submit(expire)
            links("create", n)
            times["incoming_ready"] = time.monotonic()
            if mode == "reactive":
                expiry.result()
            times["install_start"] = time.monotonic()
            apply(plan["delta"])
            times["install_end"] = time.monotonic()
            expiry.result()
        time.sleep(4)
        with open(out+".json", "w") as f:
            json.dump(times, f)
    finally:
        for probe in probes:
            if probe.poll() is None:
                probe.send_signal(signal.SIGINT)
            probe.wait()
