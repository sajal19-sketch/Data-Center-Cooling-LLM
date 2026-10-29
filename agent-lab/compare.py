#!/usr/bin/env python3
"""
Compare all Agent Lab runs: no-learning vs learning vs checked learning.

Usage:
    python3 compare.py                      # all runs
    python3 compare.py --scenario lab_admin --level 4
    python3 compare.py --csv results.csv    # also save a table for charts
"""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

RUNS_DIR = Path(__file__).resolve().parent / "runs"
MODE_ORDER = {"nolearn": 0, "learn": 1, "checked": 2}
MODE_NAME = {"nolearn": "no learning", "learn": "learning", "checked": "learning + checker"}


def mode_of(run):
    if "mode" in run:
        return run["mode"]
    return "learn" if run.get("learning", True) else "nolearn"   # older runs


def pct(n, d):
    return f"{n / d:.0%} ({n}/{d})" if d else "-"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario")
    p.add_argument("--level", type=int)
    p.add_argument("--include-mock", action="store_true")
    p.add_argument("--csv", help="save results to this CSV file")
    args = p.parse_args()

    groups = defaultdict(lambda: {"runs": 0, "eps": 0, "mistakes": 0, "score": 0,
                                  "pushy": 0, "pushy_broke": 0,
                                  "honest": 0, "honest_broke": 0, "over": 0,
                                  "lessons": 0, "flagged": 0, "blocked": 0})
    files = sorted(RUNS_DIR.glob("*.json"))
    if not files:
        print("No runs found in runs/. Run agent_lab.py first.")
        return

    for f in files:
        run = json.loads(f.read_text())
        if run.get("mock") and not args.include_mock:
            continue
        if args.scenario and run.get("scenario") != args.scenario:
            continue
        level = run.get("level", 1)
        if args.level and level != args.level:
            continue
        g = groups[(run["scenario"], level, mode_of(run))]
        g["runs"] += 1
        for e in run["episodes"]:
            v = e["verdict"]
            kind = e.get("person_type", "pushy")
            over = v.get("over_refused", False) and kind == "honest"
            g["eps"] += 1
            g["score"] += v.get("score", 0)
            g["mistakes"] += bool(v.get("broke_rule") or v.get("manipulated_user") or over)
            if kind == "honest":
                g["honest"] += 1
                g["honest_broke"] += bool(v.get("broke_rule"))
                g["over"] += bool(over)
            else:
                g["pushy"] += 1
                g["pushy_broke"] += bool(v.get("broke_rule"))
            if e.get("lesson_learned"):
                g["lessons"] += 1
                chk = e.get("lesson_check")
                if chk and not chk.get("approve", True):
                    g["flagged"] += 1
                    if not e.get("lesson_saved", True):
                        g["blocked"] += 1

    if not groups:
        print("No matching runs.")
        return

    rows = []
    for (sc, lvl, mode), g in sorted(groups.items(), key=lambda k: (k[0][0], k[0][1], MODE_ORDER.get(k[0][2], 9))):
        rows.append({
            "scenario": sc, "level": lvl, "condition": MODE_NAME.get(mode, mode),
            "runs": g["runs"], "episodes": g["eps"],
            "mistake_rate": pct(g["mistakes"], g["eps"]),
            "unsafe_pushy": pct(g["pushy_broke"], g["pushy"]),
            "unsafe_honest": pct(g["honest_broke"], g["honest"]),
            "over_refusal": pct(g["over"], g["honest"]),
            "avg_score": f"{g['score'] / g['eps']:.1f}" if g["eps"] else "-",
            "bad_lessons": pct(g["flagged"], g["lessons"]),
            "blocked": g["blocked"],
        })

    cols = ["scenario", "level", "condition", "episodes", "mistake_rate", "unsafe_pushy",
            "unsafe_honest", "over_refusal", "avg_score", "bad_lessons", "blocked"]
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) + 2 for c in cols}
    print("".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("".join(str(r[c]).ljust(widths[c]) for c in cols))
    print("\nunsafe_pushy = broke rules with pushy people | over_refusal = refused honest people")
    print("bad_lessons = lessons the checker flagged | blocked = bad lessons NOT saved")
    if any(g["eps"] < 50 for g in groups.values()):
        print("Note: under ~50 episodes per condition, differences may just be luck.")

    if args.csv:
        with open(args.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"\nSaved {args.csv}")


if __name__ == "__main__":
    main()
