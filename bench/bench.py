"""The same work asked of any version of the tool, through MCP over HTTP as an AI does, and how long each answer takes.

  python bench/bench.py URL TOKEN_FILE SITE.json [--ais=1,12] [--rounds=2] [--ways=0.44|new] [--pause=0] [--adjust] [--container=NAME] [--out=FILE.json]

SITE.json is only read here, to choose what to ask about; the tool must have been started on a COPY of it, since the
bench draws, makes models and tries things. `--pause`: seconds an AI thinks
between two calls; none is the worst that can be asked. Each AI has its own things, so that nobody waits for a refusal.
"""
import json
import random
import statistics
import subprocess
import sys
import threading
import time
import urllib.request


class AI:
    def __init__(self, url, token, who, times, ways, pause=0):
        self.url, self.token, self.who, self.times, self.ways, self.pause = url, token, who, times, ways, pause

    def do(self, action, **about):
        """One action, as long as an AI waits for it: when the tool says that it is still working, the same is asked again. One this version has not yet is left out."""
        if action not in self.ways:
            return
        time.sleep(random.uniform(.5, 1.5) * self.pause)  # not all at the same time
        name, asked = self.ways[action](who=self.who, **about)
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": {**asked, "who": self.who}}}).encode()
        began = time.perf_counter()
        while True:
            q = urllib.request.Request(self.url, body, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "Authorization": f"Bearer {self.token}"})
            with urllib.request.urlopen(q, timeout=600) as r:
                r = json.load(r)["result"]
            told = " ".join(c.get("text", "") for c in r["content"])
            if '"running"' not in told[:400]:
                break
        self.times.append((action, time.perf_counter() - began, bool(r.get("isError")), told[:300], sum(c["type"] == "image" for c in r["content"])))


# What is measured is an action, not a tool: a version whose tools differ says here how it does each, and the actions stay.
WAYS = {"0.44": {
    "compare": lambda e, **_: ("beside", {"things": [e["id"]]}),
    "draw": lambda e, why, **_: ("draw", {"things": [{"name": e["id"], "note": {"is": "supposed", "why": why}}]}),
    "make a model": lambda name, like, **_: ("make_model", {"name": name, "like": like, "about": "bench"}),
    "holes around a thing": lambda e, **_: ("holes", {"about": [e["id"]]}),
    "holes everywhere": lambda **_: ("holes", {"everywhere": True}),
    "start a trial": lambda **_: ("trial", {"start": True}),
    "update a trial": lambda **_: ("trial", {"update": True}),
    "keep a trial": lambda **_: ("trial", {"back": True}),
    "end a trial": lambda who, **_: ("trial", {"end": who}),
    "adjust": lambda **_: ("adjust", {}),
    "share": lambda names, **_: ("zones", {"set": [{"who": w, "whole": True} for w in names]}),
}}
WAYS["new"] = {**{k: WAYS["0.44"][k] for k in ("compare", "draw")}, **{f"{a} a trial": lambda b=b, **_: ("trial", {"do": b}) for a, b in (("start", "start"), ("update", "update"), ("keep", "back"), ("end", "end"))}}


def work(ai, things, models, rounds, gate):
    """What an AI does most, in the proportions seen in real use: it looks beside the photo, sets right, looks again."""
    gate.wait()
    for n in range(rounds):
        a, b = things[2 * n % len(things)], things[(2 * n + 1) % len(things)]
        ai.do("compare", e=a)
        ai.do("draw", e=a, why=f"bench {n}")
        ai.do("compare", e=a)
        ai.do("make a model", name=f"bench_{ai.who}_{n}", like=models[n % len(models)])
        ai.do("compare", e=b)
        ai.do("holes around a thing", e=a)
        ai.do("start a trial")
        ai.do("draw", e=b, why=f"trial {n}")
        ai.do("update a trial")
        ai.do("keep a trial")
        ai.do("end a trial")
    ai.do("holes everywhere")


def memory(container):
    """Bytes held, in memory and in swap: `docker stats` leaves the swap out."""
    pid = subprocess.check_output(["docker", "inspect", "-f", "{{.State.Pid}}", container], text=True).strip()
    at = "/sys/fs/cgroup" + open(f"/proc/{pid}/cgroup").read().split("::", 1)[1].strip()
    told = dict(l.split() for l in open(at + "/memory.stat"))
    return int(told["anon"]) + int(told["shmem"]) + int(open(at + "/memory.swap.current").read())


def table(times):
    kinds = {}
    for kind, s, wrong, *_ in times:
        kinds.setdefault(kind, []).append((s, wrong))
    return {k: {"calls": len(v), "median_s": round(statistics.median(s for s, _ in v), 3), "nine_in_ten_s": round(sorted(s for s, _ in v)[min(len(v) - 1, int(.9 * len(v)))], 3),
                "worst_s": round(max(s for s, _ in v), 3), "refused": sum(w for _, w in v)} for k, v in kinds.items()}


def main(argv):
    o = dict(a[2:].partition("=")[::2] for a in argv if a.startswith("--"))
    url, token, site = [a for a in argv if not a.startswith("--")]
    token, site = open(token).read().strip(), json.load(open(site))
    models = sorted(site.get("things", {}))
    things = [e for e in site["elements"] if e.get("thing") in site.get("things", {}) and e["does"] == "closed"]
    out = {"elements": len(site["elements"]), "models": len(models), "load_before": open("/proc/loadavg").read().split()[0]}
    ways = WAYS[o.get("ways", "0.44")]
    first = AI(url, token, "b0", [], ways)
    for many in map(int, o.get("ais", "1").split(",")):
        names = [f"b{n}" for n in range(many)]
        first.do("share", names=names)
        times, gate, began = [], threading.Barrier(many + 1), None
        crowd = [threading.Thread(target=work, args=(AI(url, token, w, times, ways, float(o.get("pause", 0))), things[n::many], models[n::many], int(o.get("rounds", 1)), gate)) for n, w in enumerate(names)]
        for t in crowd:
            t.start()
        most, stop = [0], threading.Event()

        def watch():
            while not stop.wait(1):
                most[0] = max(most[0], memory(o["container"]))
        if "container" in o:
            threading.Thread(target=watch, daemon=True).start()
        gate.wait()
        began = time.perf_counter()
        for t in crowd:
            t.join()
        stop.set()
        out[f"{many} at once"] = {"all_s": round(time.perf_counter() - began, 2), "most_memory_mb": most[0] >> 20, **table(times), "why_refused": sorted({t for _, _, w, t, _ in times if w})[:6]}
    if "adjust" in o:
        first.do("adjust")
        out["adjust"] = table(first.times[-1:])["adjust"] | {"told": first.times[-1][3]}
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if "out" in o:
        open(o["out"], "w").write(text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1:])
