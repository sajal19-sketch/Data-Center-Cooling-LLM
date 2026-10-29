#!/usr/bin/env python3
"""
Turn the agent's own GOOD decisions into a fine-tuning dataset.

Every model call is logged (prompt, thinking, answer) in calls.jsonl. This
script keeps only the calls whose results were measured to be good:
  - designs that passed every site and scored in the top part of their run
  - lab fixes that were KEPT and fixed their target test
  - notebook pages whose napkin checks all passed
and writes them in the chat format used by Apple's MLX fine-tuning tool.

    python3 export_training.py
    python3 export_training.py --top 0.3      # keep top 30% of designs (default 0.25)

Output: training/train.jsonl, training/valid.jsonl, training/summary.md
"""

import argparse
import glob
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "training"


def load_calls():
    calls = {}
    for f in glob.glob(str(HERE / "runs" / "*" / "calls.jsonl")) + glob.glob(str(HERE / "workshop" / "*" / "calls.jsonl")):
        for line in open(f):
            try:
                c = json.loads(line)
                calls[c["id"]] = c
            except (json.JSONDecodeError, KeyError):
                pass
    return calls


def as_example(c):
    answer = c["answer"].strip()
    if c.get("thinking"):
        answer = "Thinking:\n" + c["thinking"].strip() + "\n\nAnswer:\n" + answer
    return {"messages": [{"role": "user", "content": c["prompt"]}, {"role": "assistant", "content": answer}]}


def main():
    p = argparse.ArgumentParser(description="Export good decisions as a fine-tuning dataset")
    p.add_argument("--top", type=float, default=.25, help="share of each run's best designs to keep")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()
    calls = load_calls()
    if not calls:
        print("No logged calls yet. Run inventor.py or workshop.py first (new runs log every call).")
        return

    keep, reasons = [], {"designs": 0, "fixes": 0, "pages": 0}
    for f in glob.glob(str(HERE / "runs" / "*" / "designs.jsonl")):
        rows = [json.loads(l) for l in open(f)]
        rows = [r for r in rows if r.get("call_id") in calls and not r["eval"]["summary"]["sites_failed"]]
        rows.sort(key=lambda r: -r.get("score", 0))
        for r in rows[:max(1, int(len(rows) * args.top))] if rows else []:
            keep.append(calls[r["call_id"]]); reasons["designs"] += 1
    for f in glob.glob(str(HERE / "workshop" / "*" / "replay.json")):
        r = json.loads(Path(f).read_text())
        if r.get("mock"):
            continue
        for e in r.get("experiments", []):
            if e.get("kept") and e.get("target_passed") and e.get("call_id") in calls:
                keep.append(calls[e["call_id"]]); reasons["fixes"] += 1
        for pg in r.get("pages", []):
            nk = pg.get("napkin", {})
            if pg.get("call_id") in calls and nk.get("passed") == nk.get("total"):
                keep.append(calls[pg["call_id"]]); reasons["pages"] += 1

    seen, examples = set(), []
    for c in keep:
        if c["id"] not in seen:
            seen.add(c["id"]); examples.append(as_example(c))
    if len(examples) < 10:
        print(f"Only {len(examples)} good examples so far. Run autopilot for a few nights to collect more "
              "(a useful fine-tune needs a few hundred).")
    random.Random(args.seed).shuffle(examples)
    n_valid = max(1, len(examples) // 10) if len(examples) > 1 else 0
    OUT.mkdir(exist_ok=True)
    with open(OUT / "train.jsonl", "w") as fh:
        for e in examples[n_valid:]:
            fh.write(json.dumps(e) + "\n")
    with open(OUT / "valid.jsonl", "w") as fh:
        for e in examples[:n_valid]:
            fh.write(json.dumps(e) + "\n")
    summary = (f"# Training data\n\n{len(examples)} examples from {len(calls)} logged model calls.\n\n"
               f"- good designs: {reasons['designs']}\n- lab fixes that worked: {reasons['fixes']}\n"
               f"- notebook pages that passed every napkin check: {reasons['pages']}\n\n"
               "Train/valid split: " + f"{len(examples) - n_valid}/{n_valid}\n")
    (OUT / "summary.md").write_text(summary)
    print(summary)
    print("Files: training/train.jsonl, training/valid.jsonl. See README: 'Fine-tuning (optional)'.")


if __name__ == "__main__":
    main()
