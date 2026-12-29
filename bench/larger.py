"""A plan several times as large, to see whether the tool still follows: python bench/larger.py SITE.json TIMES OUT.json

The same things again beside the first ones, each with a name, an identifier and a model of its own. Photos stay as they are.
"""
import copy
import json
import sys

path, times, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
site = json.load(open(path))
wide = site["extent"]["width_m"]
first, models = site["elements"], site.get("things", {})
elements = list(first)
for n in range(1, times):
    for e in copy.deepcopy(first):
        e["id"], e["name"] = f"{e['id']}-x{n}", f"{e['name']} x{n}"
        if e.get("thing") in models:
            e["thing"] += f"_x{n}"
        s = e["shape"]
        if "points" in s:
            s["points"] = [[x + n * wide, *r] for x, *r in s["points"]]
        else:
            s["x"] += n * wide
        elements.append(e)
site["elements"] = elements
site["things"] = {k + ("" if not n else f"_x{n}"): v for n in range(times) for k, v in models.items()}
site["extent"]["width_m"] = wide * times
json.dump(site, open(out, "w"), ensure_ascii=False)
