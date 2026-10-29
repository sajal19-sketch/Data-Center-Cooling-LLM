#!/usr/bin/env python3
"""
Re-score every past lab session with the fixed winter-freeze test (v2).

v1 of the freeze test only looked for antifreeze words in the coolant name, so a fluid with no water in it
(e.g. "Water-free organic fluid") was wrongly treated as water that freezes. Only that test changed, so this
script re-checks it on the saved designs and recounts. No simulation is re-run.

    python3 rescore.py
"""
import glob, json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import labtests as LAB

HERE = Path(__file__).parent


def recount(results, design):
    old_freeze = next((t["passed"] for t in results if t["id"] == "freeze"), True)
    safe, _ = LAB.freeze_safe(design.get("coolant", ""))
    outdoor = any(m.get("method") in LAB.OUTDOOR for m in design.get("heat_rejection", []))
    new_freeze = safe or not outdoor
    total = sum(t["passed"] for t in results)
    return total - old_freeze + new_freeze, old_freeze, new_freeze


rows = []
for f in sorted(glob.glob(str(HERE / "workshop" / "*" / "replay.json"))):
    try:
        r = json.loads(Path(f).read_text())
    except (json.JSONDecodeError, OSError):
        continue
    if r.get("mock"):
        continue
    sess = Path(f).parent.name
    try:
        night = (datetime.strptime(sess, "%Y%m%d_%H%M%S") - timedelta(hours=12)).strftime("%b %d")
    except ValueError:
        night = "?"
    first_old = sum(t["passed"] for t in r["initial"]["results"])
    first_new, fo, fn = recount(r["initial"]["results"], r["initial"]["design"])
    final_old = sum(t["passed"] for t in r["final"]["results"])
    final_new, _, _ = recount(r["final"]["results"], r["final"]["design"])
    rows.append({"night": night, "session": sess, "name": r["final"]["design"]["name"],
                 "coolant": r["initial"]["design"].get("coolant", ""), "first_old": first_old, "first_new": first_new,
                 "final_old": final_old, "final_new": final_new, "freeze_was_wrong": (not fo) and fn,
                 "still_failing": [t["id"] for t in r["final"]["results"] if not t["passed"] and t["id"] != "freeze"]})

if not rows:
    raise SystemExit("No lab sessions found in workshop/.")

print(f"{'Night':<7} {'Session':<16} {'Prototype':<26} {'First build':>12} {'Final':>9}  First-build coolant")
for x in rows:
    print(f"{x['night']:<7} {x['session']:<16} {x['name'][:25]:<26} {x['first_old']:>4} -> {x['first_new']:<4} "
          f"{x['final_old']:>2} -> {x['final_new']:<3} {x['coolant'][:40]}" + ("   (freeze fail was a test bug)" if x["freeze_was_wrong"] else ""))

print("\nPer night (first build = before any fixes):")
by = defaultdict(list)
for x in rows:
    by[x["night"]].append(x)
summary = []
for n, xs in by.items():
    k = len(xs)
    s = {"night": n, "sessions": k,
         "first_old": round(sum(x["first_old"] for x in xs) / k, 2), "first_new": round(sum(x["first_new"] for x in xs) / k, 2),
         "worst_first_new": min(x["first_new"] for x in xs),
         "final_new": round(sum(x["final_new"] for x in xs) / k, 2),
         "freeze_bug_hits": sum(x["freeze_was_wrong"] for x in xs)}
    summary.append(s)
    print(f"  {n}: {k} sessions | first build {s['first_old']:.1f} -> {s['first_new']:.1f}/10 (worst {s['worst_first_new']}) | "
          f"final {s['final_new']:.1f}/10 | wrongly failed freeze: {s['freeze_bug_hits']}")
allx = rows
print(f"\nAll {len(allx)} sessions: wrongly failed freeze in {sum(x['freeze_was_wrong'] for x in allx)} first builds.")
still = defaultdict(int)
for x in allx:
    for t in x["still_failing"]:
        still[t] += 1
print("Final prototypes still failing: " + (", ".join(f"{t} ({c})" for t, c in sorted(still.items(), key=lambda kv: -kv[1])) or "nothing"))
(HERE / "rescore.json").write_text(json.dumps({"sessions": rows, "nights": summary}, indent=1))
print("Saved rescore.json")
