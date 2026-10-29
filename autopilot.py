#!/usr/bin/env python3
"""
Autopilot: let the agent work all night and keep getting better.

Each cycle:
  1. inventor.py  - quick search of new designs (adds to the lab notebook)
  2. workshop.py  - a full paper -> lab session that builds on everything so far
Then it records whether it's improving, and starts the next cycle.

    caffeinate -i python3 autopilot.py --hours 8
    python3 autopilot.py --hours 8 --no-deep        # faster, less thinking
    python3 autopilot.py --cycles 1 --mock          # test without a model

Progress is saved after every cycle in autopilot/progress.md, so you can stop
it any time with Ctrl+C.
"""

import argparse
import glob
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "autopilot"


def newest(pattern):
    files = sorted(glob.glob(str(HERE / pattern)))
    return Path(files[-1]) if files else None


def run(cmd, log):
    print(f"\n$ {' '.join(cmd[1:])}", flush=True)
    with open(log, "a") as fh:
        fh.write(f"\n\n===== {datetime.now():%H:%M:%S} {' '.join(cmd[1:])}\n")
        fh.flush()
        p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in p.stdout:
            fh.write(line)
            if any(k in line for k in ("Best so far", "BREAKTHROUGH", "Chose page", "First build",
                                       "Experiment", "result:", "Final prototype", "Lab report", "Report")):
                print("   " + line.rstrip(), flush=True)
        return p.wait()


def summarize_cycle(n, started, inv_dir, ws_dir):
    row = {"cycle": n, "time": started, "minutes": None}
    if inv_dir and (inv_dir / "designs.jsonl").exists():
        rows = [json.loads(l) for l in open(inv_dir / "designs.jsonl")]
        ok = [r for r in rows if not r["eval"]["summary"]["sites_failed"]]
        row["designs"] = len(rows)
        row["best_score"] = max((r["score"] for r in rows), default=0)
        row["best_physics"] = max((r["eval"]["summary"]["physics_score"] for r in rows), default=0)
        row["best_pue"] = min((r["eval"]["summary"]["avg_pue"] for r in ok), default=None)
        row["failed_share"] = round(1 - len(ok) / len(rows), 2) if rows else None
    if ws_dir and (ws_dir / "replay.json").exists():
        r = json.loads((ws_dir / "replay.json").read_text())
        row["prototype"] = r["final"]["design"]["name"]
        row["first_build"] = sum(t["passed"] for t in r["initial"]["results"])
        pf = r.get("preflight") or {}
        if pf.get("checks"):
            row["paper"] = pf.get("paper_passed")
        row["final_tests"] = sum(t["passed"] for t in r["final"]["results"])
        row["fixes_kept"] = sum(e["kept"] for e in r["experiments"])
        row["fixes_tried"] = len(r["experiments"])
        row["session"] = ws_dir.name
    return row


def bar(v, vmax, width=20):
    if v is None:
        return ""
    n = int(round(width * max(0, v) / vmax)) if vmax else 0
    return "█" * n + "·" * (width - n)


def write_progress(rows):
    OUT.mkdir(exist_ok=True)
    (OUT / "log.json").write_text(json.dumps(rows, indent=1))
    L = ["# Autopilot progress", "", f"Updated {datetime.now():%Y-%m-%d %H:%M}", "",
         "| Cycle | Designs | Best score | Best PUE | Failed % | Prototype | On paper | First build | Final | Fixes kept |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['cycle']} | {r.get('designs', '-')} | {r.get('best_score', '-')} | {r.get('best_pue', '-')} | "
                 f"{int(100 * r['failed_share']) if r.get('failed_share') is not None else '-'} | {r.get('prototype', '-')} | "
                 f"{str(r['paper']) + '/10' if r.get('paper') is not None else '-'} | {r.get('first_build', '-')}/10 | {r.get('final_tests', '-')}/10 | "
                 f"{r.get('fixes_kept', '-')}/{r.get('fixes_tried', '-')} |")
    L += ["", "## Lab tests passed by the final prototype, per cycle", "```"]
    for r in rows:
        L.append(f"cycle {r['cycle']:>2}  {bar(r.get('final_tests'), 10)}  {r.get('final_tests', '-')}/10")
    L += ["```", "", "## Is it improving?"]
    finals = [r["final_tests"] for r in rows if r.get("final_tests") is not None]
    firsts = [r["first_build"] for r in rows if r.get("first_build") is not None]
    if len(finals) >= 4:
        h = len(finals) // 2
        a, b = sum(finals[:h]) / h, sum(finals[h:]) / (len(finals) - h)
        fa, fb = sum(firsts[:h]) / h, sum(firsts[h:]) / (len(firsts) - h)
        L.append(f"- Final prototypes: first half average {a:.1f}/10, second half {b:.1f}/10 "
                 f"({'better' if b > a + .25 else 'worse' if b < a - .25 else 'about the same'}).")
        L.append(f"- First builds (before any fixes): {fa:.1f}/10 -> {fb:.1f}/10. "
                 "If this rises, the agent is designing better ideas from the start, not just fixing more.")
        L.append("- With this few cycles, small differences can be luck. Look for a steady trend.")
    else:
        L.append("- Needs at least 4 cycles to compare.")
    pairs = [(r["paper"], r["first_build"]) for r in rows if r.get("paper") is not None]
    if pairs:
        helped = sum(b > a for a, b in pairs)
        L.append(f"- Pre-flight check (it reviews its design against its own lab record before building): "
                 f"on paper {sum(a for a, _ in pairs) / len(pairs):.1f}/10 -> first build "
                 f"{sum(b for _, b in pairs) / len(pairs):.1f}/10; it helped in {helped} of {len(pairs)} cycles.")
    L += ["", "Replay any session in 3D:  python3 replay.py <session>"]
    (OUT / "progress.md").write_text("\n".join(L))


def main():
    p = argparse.ArgumentParser(description="Run the inventor + workshop in a loop, overnight")
    p.add_argument("--hours", type=float, default=8, help="stop starting new cycles after this many hours")
    p.add_argument("--cycles", type=int, default=0, help="or: run exactly this many cycles")
    p.add_argument("--designs", type=int, default=12, help="inventor designs per cycle")
    p.add_argument("--no-deep", action="store_true", help="skip the thinking step (faster)")
    p.add_argument("--model", default="qwen2.5:7b")
    p.add_argument("--mock", action="store_true", help="fake model, to test the loop")
    args = p.parse_args()

    if args.mock:
        globals()["OUT"] = HERE / "autopilot_mock"      # keep test output separate
    deep = [] if args.no_deep else ["--deep"]
    mock = ["--mock"] if args.mock else []
    py = sys.executable
    OUT.mkdir(exist_ok=True)
    log = OUT / f"run_{datetime.now():%Y%m%d_%H%M}.log"
    rows = json.loads((OUT / "log.json").read_text()) if (OUT / "log.json").exists() else []
    if args.mock:
        rows = []
    end = datetime.now() + timedelta(hours=args.hours)
    print(f"Autopilot started {datetime.now():%H:%M}. "
          + (f"{args.cycles} cycles." if args.cycles else f"New cycles until {end:%H:%M}.")
          + f" Thinking: {'off' if args.no_deep else 'on'}. Full log: {log.relative_to(HERE)}")
    n = len(rows)
    done = 0
    try:
        while True:
            if args.cycles and done >= args.cycles:
                break
            if not args.cycles and datetime.now() >= end:
                break
            n += 1
            t0 = time.time()
            started = datetime.now().isoformat(timespec="minutes")
            print(f"\n================ Cycle {n} ({datetime.now():%H:%M}) ================")
            run([py, "inventor.py", "--designs", str(args.designs), "--keep-going", "--model", args.model,
                 "--seed", str(n)] + deep + mock, log)
            inv_dir = newest(("runs_mock" if args.mock else "runs") + "/*/")
            run([py, "workshop.py", "--model", args.model, "--seed", str(n)] + deep + mock, log)
            ws_dir = newest(("workshop_mock" if args.mock else "workshop") + "/*/")
            row = summarize_cycle(n, started, inv_dir, ws_dir)
            row["minutes"] = round((time.time() - t0) / 60, 1)
            rows.append(row)
            write_progress(rows)
            done += 1
            print(f"\nCycle {n} done in {row['minutes']} min: prototype {row.get('prototype')} passed "
                  f"{row.get('final_tests')}/10 (first build {row.get('first_build')}/10). "
                  f"Progress: {OUT.relative_to(HERE)}/progress.md")
    except KeyboardInterrupt:
        print(f"\nStopped. Progress so far is in {OUT.relative_to(HERE)}/progress.md")
    write_progress(rows)


if __name__ == "__main__":
    main()
