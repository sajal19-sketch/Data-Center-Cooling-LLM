#!/usr/bin/env python3
"""
Inventor's Workshop - the agent works like a real inventor.

STAGE 1 - STUDY      Read the knowledge base, every past trial (runs/*/designs.jsonl),
                     the lab notebook and earlier lab results.
STAGE 2 - PAPER      Think on paper and in the mind: first principles, thought
                     experiments, a mental prototype, inversion, analogy. Each
                     concept gets 'napkin math' checks (no full simulation).
STAGE 3 - CHOOSE     The inventor reviews its notebook pages and picks one idea.
STAGE 4 - LAB        Build it in a virtual 1 MW pilot data center and run 10 tests
                     (heat wave, equipment failure, outage, freeze, 100 MW scale-up,
                     cost...). For each failure: hypothesis -> one change ->
                     re-run all tests -> keep it if it helped, revert if not.
STAGE 5 - REPORT     Lab report with notebook pages, experiment log, final prototype.

    python3 workshop.py --mock          # test without a model
    python3 workshop.py                 # real session (about 30-60 min)
"""

import argparse
import copy
import glob
import json
import random
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import inventor as INV
import labtests as LAB
import physics
from notebook import Notebook

HERE = Path(__file__).resolve().parent
bold, dim, green, red, yellow, cyan = INV.bold, INV.dim, INV.green, INV.red, INV.yellow, INV.cyan

THINKING_METHODS = [
    ("First principles",
     "Forget every existing product. Ask: where can 1 MW of heat physically go? List every possible sink "
     "(air, sky, ground, water bodies, time via storage, turning heat into something useful). Which sink is "
     "colder than the coolant even at 3 pm in Phoenix? Build the design from that answer."),
    ("Thought experiment",
     "Like Einstein imagining riding a beam of light: imagine riding along with one watt of heat, from the chip "
     "at 3 pm on Phoenix's hottest day to its final destination. Describe each step and where it gets stuck. "
     "Then invent the thing that removes that bottleneck."),
    ("Mental prototype",
     "Like Tesla, who said he built and ran machines in his mind before building them: picture your machine "
     "fully built. Run it in your mind through one full day and one full year, a heat wave, a pump failure and "
     "a frozen winter night. Find where it breaks and fix it in your mind before you write the design."),
    ("Inversion",
     "Instead of asking how to remove heat better, ask: what would make the problem disappear? "
     "(For example: chips that are happy at higher temperatures, heat that is wanted somewhere, rejecting heat "
     "only when it is easy.) Design around that."),
    ("Analogy",
     "Find a system in nature or another industry that already solves 'get rid of lots of heat without water in "
     "a hot place' (desert animals, termite mounds, spacecraft, car engines, power plants, buildings). "
     "Copy its principle, not its look."),
    ("Learn from the record",
     "Study the best past design and the most common failures from your past trials and lab tests. "
     "Find the smallest new idea that removes the biggest remaining failure."),
]

CONCEPT_SCHEMA = """Reply ONLY with JSON in exactly this shape:
{
  "thinking_method": "which method you used",
  "thought_experiment": "your thinking, step by step, in 4-8 sentences",
  "key_insight": "the one idea everything depends on",
  "napkin_math": "a rough calculation that shows it can work (numbers and units)",
  "design": { ...the design JSON, same fields as below... }
}
The design object must follow this shape:
""" + INV.SCHEMA.split("\n", 1)[1]


# ------------------------------------------------------------------ memory

def lab_lessons():
    """What earlier lab sessions showed: which tests first builds fail, what fixed them, and the
    trade-off that no session has broken yet. Built from measured results, not the model's opinion."""
    reps = []
    for f in sorted(glob.glob(str(HERE / "workshop" / "*" / "replay.json"))):
        try:
            r = json.loads(Path(f).read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if not r.get("mock"):
            reps.append(r)
    if not reps:
        return ""
    n = len(reps)
    first_fail, fixes, final_fail = Counter(), {}, Counter()
    names = {}
    for r in reps:
        for t in r["initial"]["results"]:
            names[t["id"]] = t["name"]
            if not t["passed"]:
                first_fail[t["id"]] += 1
        for t in r["final"]["results"]:
            if not t["passed"]:
                final_fail[t["id"]] += 1
        for e in r.get("experiments", []):
            if e.get("kept") and e.get("target_passed"):
                fixes.setdefault(e["target_id"], []).append(e.get("change", ""))
    L = [f"LAB RECORD from {n} earlier lab session(s) (measured results - design so these don't happen again):"]
    for tid, c in first_fail.most_common(4):
        fx = fixes.get(tid)
        L.append(f"- First builds failed '{names.get(tid, tid)}' in {c} of {n} sessions."
                 + (f" What fixed it: {fx[-1]}" if fx else " Nothing has fixed it yet."))
    if final_fail.get("economics", 0) >= max(2, n // 2) and final_fail.get("rack_density", 0) <= n // 3:
        L.append(f"- THE UNSOLVED PROBLEM: in {final_fail['economics']} of {n} sessions the final prototype still failed "
                 "'Cost and payback'. Cold plates are cheap but can't cool 600 kW racks; in-chip cooling handles 600 kW "
                 "but costs far more than its energy savings. No design has broken this trade-off. An idea that is "
                 "600 kW-capable AND pays back within 10 years would be a real step forward.")
    return "\n".join(L)


def load_memory(notes):
    designs = []
    for f in sorted(glob.glob(str(HERE / "runs" / "*" / "designs.jsonl"))):
        for line in open(f):
            try:
                designs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    lab_hist = []
    if (HERE / "lab_history.json").exists():
        lab_hist = json.loads((HERE / "lab_history.json").read_text())

    lines = [f"YOUR RECORD: {len(designs)} past designs tested in simulation, {len(lab_hist)} lab sessions."]
    if designs:
        seen, best = set(), []
        for e in sorted(designs, key=lambda e: -e.get("score", 0)):
            d = e["eval"]["design"]
            key = (d["chip_interface"], tuple(sorted(m["method"] for m in d["heat_rejection"])), d["trim"])
            if key in seen:
                continue
            seen.add(key)
            best.append(e)
            if len(best) == 6:
                break
        lines.append("Best past designs (different families):")
        for e in best:
            d, s = e["eval"]["design"], e["eval"]["summary"]
            lines.append(f"- {d['name']}: {d['chip_interface']}, {', '.join(m['method'] for m in d['heat_rejection'])}, "
                         f"storage {d['thermal_storage_hours']} h, backup {d['trim']}, supply {d['supply_temp_C']}C -> "
                         f"physics {s['physics_score']}, PUE {s['avg_pue']}, score {e.get('score')}")
        fails = Counter(r.split(".")[0] for e in designs for r in e["eval"]["summary"].get("fail_reasons", []))
        n_failed = sum(1 for e in designs if e["eval"]["summary"].get("sites_failed"))
        lines.append(f"{n_failed} of {len(designs)} past designs overheated at one or more sites.")
        for r, c in fails.most_common(4):
            lines.append(f"- failed {c}x: {r}")
        flaws = Counter()
        for e in designs:
            for f in e.get("critic", {}).get("flaws", []):
                if f.get("severity") in ("fatal", "major"):
                    t = f.get("flaw", "").lower()
                    for k in ("area", "storage", "cost", "humid", "maintenance", "leak", "prototype", "land"):
                        if k in t:
                            flaws[k] += 1
        if flaws:
            lines.append("Critics most often worried about: " + ", ".join(f"{k} ({c}x)" for k, c in flaws.most_common(5)))
    if lab_hist:
        lines.append("Earlier lab sessions:")
        for h in lab_hist[-4:]:
            lines.append(f"- {h['name']}: passed {h['passed']}/{h['total']} lab tests; still failing: "
                         f"{', '.join(h['failed']) or 'none'}")
    lab = lab_lessons()
    if lab:
        lines.append(lab)
    nb = notes.as_prompt()
    if nb:
        lines.append(nb)
    return "\n".join(lines), len(designs)


# ------------------------------------------------------------------ mock

def install_mock():
    INV.MOCK = True
    orig = INV.mock_reply

    def mock(purpose):
        if purpose == "concept":
            m = random.choice(THINKING_METHODS)[0]
            return json.dumps({"thinking_method": m,
                               "thought_experiment": "Mock thinking: follow the watt of heat from chip to sky.",
                               "key_insight": "Mock insight.", "napkin_math": "1 MW / 50 W/m2 = 20,000 m2",
                               "design": json.loads(orig("design"))})
        if purpose == "choose":
            return json.dumps({"choice": 1, "why": "Mock: most tests passed on paper.", "refinement": "none"})
        if purpose == "preflight":
            d = json.loads(orig("design"))
            d["coolant"] = "water-glycol"
            return json.dumps({"checks": [{"mistake": "Winter freeze", "already_ok": False,
                                           "change": "coolant -> water-glycol"}], "design": d})
        if purpose == "experiment":
            d = json.loads(orig("design"))
            d["thermal_storage_hours"] = random.choice([0.5, 1, 2, 4])
            d["trim"] = "chiller"
            return json.dumps({"hypothesis": "Mock: more storage and a chiller backup will fix it.",
                               "change": "add storage, chiller backup", "prediction": "test passes", "design": d})
        return orig(purpose)
    INV.mock_reply = mock


# ------------------------------------------------------------------ stages

def think(kb_text, memory, method, model):
    name, how = method
    prompt = (
        "You are an inventor working in your notebook. Great inventors didn't start from products; "
        "they started from deep understanding, thought experiments and mental pictures of the machine, and "
        "only then built it. Work that way.\n\n"
        f"THE PROBLEM: data centers need cooling with zero fresh water, using less energy than today's best "
        "zero-water design, in every climate (Phoenix at 50C, humid Singapore, frozen Finland), for 600 kW AI "
        "racks, small enough for a 100 MW campus, and affordable.\n\n"
        f"{kb_text}\n\n{memory}\n\n{INV.BUILDING_BLOCKS}\n\n{INV.HARD_LIMITS}\n\n"
        + INV.past_examples()
        + f"YOUR THINKING METHOD FOR THIS PAGE: {name}. {how}\n\n{CONCEPT_SCHEMA}"
    )
    for _ in range(2):
        raw, thinking, cid = INV.deep_json(model, prompt, "concept", 0.9)
        data = INV.parse_json(raw)
        if isinstance(data, dict) and isinstance(data.get("design"), dict) and data["design"].get("heat_rejection"):
            data["thinking_method"] = name
            data["deep_thinking"], data["call_id"] = thinking, cid
            return data
        prompt += "\n\nYour reply was not valid JSON in the required shape. Reply with ONLY the JSON."
    return None


def choose(pages, memory, model):
    listing = []
    for i, p in enumerate(pages, 1):
        nk = p["napkin"]
        hot = ", ".join(f"{k}: {v['passive_hours_of_24']}/24 h passive" for k, v in nk["hottest_day"].items())
        fails = "; ".join(v["why"] for v in nk["checks"].values() if not v["passed"]) or "none"
        listing.append(f"{i}. {p['design']['name']} ({p['thinking_method']}): {p['key_insight']}\n"
                       f"   napkin checks passed {nk['passed']}/{nk['total']}; hottest day: {hot}\n"
                       f"   napkin problems: {fails}")
    prompt = (
        "You are the inventor reviewing your own notebook pages before going to the lab. "
        "Lab time is expensive, so pick the ONE idea most likely to become a real breakthrough: "
        "it should pass the napkin checks AND contain a genuinely new insight.\n\n"
        f"{memory}\n\nYOUR PAGES:\n" + "\n".join(listing) + "\n\n"
        'Reply ONLY with JSON: {"choice": page number, "why": "2-3 sentences", '
        '"refinement": "one improvement to make before building, or none"}'
    )
    raw, _, _ = INV.deep_json(model, prompt, "choose", 0.2)
    data = INV.parse_json(raw) or {}
    try:
        c = int(data.get("choice", 1))
    except (TypeError, ValueError):
        c = 1
    c = min(max(c, 1), len(pages))
    return c - 1, str(data.get("why", "")), str(data.get("refinement", ""))


def preflight(design, refinement, model):
    """Before building, the inventor checks its own design against the mistakes its earlier first builds made
    (measured lab record only; it does NOT see this design's test results). Like a pilot's checklist written
    from past incidents. Returns (new_design, checks) or (design, []) if there is no record yet."""
    lab = lab_lessons()
    if not lab:
        return design, []
    prompt = (
        "You are the inventor, about to build your chosen design in the lab. Before you build, do a PRE-FLIGHT "
        "CHECK against your own lab record: these are mistakes your earlier first builds really made, measured "
        "in the lab. Lab time is expensive, so don't repeat them.\n\n"
        f"{lab}\n\n{INV.BUILDING_BLOCKS}\n\n{INV.HARD_LIMITS}\n\n"
        f"YOUR DESIGN:\n{json.dumps(design, indent=1)}\n\n"
        + (f"The refinement you planned when choosing this idea: {refinement}\n\n" if refinement and refinement.lower() != "none" else "")
        + "For EACH mistake in the lab record, check the design fields. If the design already avoids it, say so. "
        "If not, make the smallest change to the design that avoids it, without weakening anything else.\n"
        'Reply ONLY with JSON: {"checks": [{"mistake": "short name", "already_ok": true/false, '
        '"change": "what you changed, or none"}], "design": {the full design, same fields}}'
    )
    for _ in range(2):
        raw, thinking, cid = INV.deep_json(model, prompt, "preflight", 0.2)
        data = INV.parse_json(raw)
        if isinstance(data, dict) and isinstance(data.get("design"), dict) and data["design"].get("heat_rejection"):
            raw_checks = data.get("checks")
            checks = [c for c in raw_checks if isinstance(c, dict)] if isinstance(raw_checks, list) else []
            return physics.clean_design(data["design"])[0], checks
        prompt += "\n\nReply with ONLY the JSON in the required shape."
    return design, []


def test_table(results):
    return "\n".join(f"- [{'PASS' if r['passed'] else 'FAIL'}] {r['name']}: {r['why']} | readings: "
                     f"{json.dumps(r['readings'])}" for r in results)


def experiment(design, results, target, history, model):
    hist = "\n".join(f"- Exp {h['n']}: {h['hypothesis']} -> {h['conclusion']}" for h in history[-6:]) or "- none yet"
    prompt = (
        "You are the inventor in the lab, testing your prototype in a 1 MW pilot data center. "
        "Work like a scientist: read the instruments, form ONE hypothesis about the cause, make ONE focused "
        "change, and predict what will happen. Don't break tests that already pass.\n\n"
        f"{INV.BUILDING_BLOCKS}\n\n{INV.HARD_LIMITS}\n\n"
        f"CURRENT PROTOTYPE:\n{json.dumps(design, indent=1)}\n\n"
        f"LAB RESULTS:\n{test_table(results)}\n\n"
        f"TEST TO FIX NOW: {target['name']}\nWhat happened: {target['why']}\nLab engineer's hint: {target['hint']}\n\n"
        f"EARLIER EXPERIMENTS (learn from these, don't repeat failures):\n{hist}\n\n"
        + past_fixes(target["id"])
        + 'Reply ONLY with JSON: {"hypothesis": "why it failed", "change": "the one change you make", '
        '"prediction": "what the instruments will show", "design": {the full updated design, same fields}}'
    )
    for _ in range(2):
        raw, thinking, cid = INV.deep_json(model, prompt, "experiment", 0.4)
        data = INV.parse_json(raw)
        if isinstance(data, dict) and isinstance(data.get("design"), dict) and data["design"].get("heat_rejection"):
            data["deep_thinking"], data["call_id"] = thinking, cid
            return data
        prompt += "\n\nReply with ONLY the JSON in the required shape."
    return None


def past_fixes(test_id, n=4):
    """In-context learning: fixes that worked (and didn't) in earlier lab sessions for this kind of test."""
    good, bad = [], []
    for f in sorted(glob.glob(str(HERE / "workshop" / "*" / "replay.json"))):
        try:
            r = json.loads(Path(f).read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if r.get("mock"):
            continue
        for e in r.get("experiments", []):
            if e.get("target_id") != test_id:
                continue
            line = f"- {e.get('change', '')} -> {e.get('before')} to {e.get('after')} tests passing"
            (good if e.get("kept") and e.get("target_passed") else bad).append(line)
    if not good and not bad:
        return ""
    out = "FROM EARLIER LAB SESSIONS, for this same test:\n"
    if good:
        out += "Fixes that WORKED:\n" + "\n".join(good[-n:]) + "\n"
    if bad:
        out += "Fixes that did NOT work (don't repeat):\n" + "\n".join(bad[-n:]) + "\n"
    return out + "\n"


def slim(results):
    return [{"id": r["id"], "name": r["name"], "passed": r["passed"], "why": r["why"], "hint": r["hint"],
             "readings": r["readings"]} for r in results]


def lab_score(results, ctx):
    return (sum(r["passed"] for r in results), ctx["eval"]["summary"]["physics_score"])


def print_results(results):
    for r in results:
        mark = green("PASS") if r["passed"] else red("FAIL")
        print(f"   {mark} {r['name']}: {dim(r['why'])}")


# ------------------------------------------------------------------ report

def write_report(path, pages, chosen, why, refinement, initial, final, final_design, history, novelty, args, n_past):
    p0, pf = sum(r["passed"] for r in initial), sum(r["passed"] for r in final)
    L = ["# Inventor's Workshop - lab report", "",
         f"{datetime.now():%Y-%m-%d %H:%M} | model {args.model} | studied {n_past} past designs", "",
         "> A virtual lab: simplified physics and stated assumptions. Passing here means the idea is worth "
         "real engineering study, not that it is proven. See 'Next steps in the real world'.", "",
         f"## Result: {final_design['name']} passed {pf}/{len(final)} lab tests (started at {p0}/{len(initial)})", ""]
    L += ["## Stage 2 - Notebook pages (thinking on paper)", ""]
    for i, p in enumerate(pages, 1):
        nk = p["napkin"]
        L += [f"### Page {i}: {p['design']['name']} - {p['thinking_method']}" + ("  ← chosen" if i - 1 == chosen else ""), "",
              f"**Thought experiment:** {p['thought_experiment']}", "",
              f"**Key insight:** {p['key_insight']}", "",
              f"**Napkin math:** {p['napkin_math']}", "",
              f"**Napkin checks:** {nk['passed']}/{nk['total']} passed. Hottest day: " +
              ", ".join(f"{k} {v['passive_hours_of_24']}/24 h without chillers" for k, v in nk["hottest_day"].items()), ""]
        L += [f"- ✗ {v['why']}" for v in nk["checks"].values() if not v["passed"]] + [""]
    L += ["## Stage 3 - Choice", "", f"**Why this idea:** {why}", "", f"**Refinement before building:** {refinement}", "",
          f"**Novelty check:** {novelty.get('novelty', '?')}/10. Closest existing: {novelty.get('closest_existing', '?')}. "
          f"{novelty.get('what_is_actually_new', '')}", ""]
    L += ["## Stage 4 - Lab tests", "", "| Test | First build | Final prototype | Final readings |", "|---|---|---|---|"]
    for a, b in zip(initial, final):
        L.append(f"| {b['name']} | {'PASS' if a['passed'] else 'FAIL'} | {'PASS' if b['passed'] else 'FAIL'} | "
                 f"{b['why']} |")
    L += ["", "### Experiment log", ""]
    if not history:
        L.append("No experiments needed.")
    for h in history:
        L += [f"**Experiment {h['n']} - fixing: {h['target']}**", f"- Hypothesis: {h['hypothesis']}",
              f"- Change: {h['change']}", f"- Prediction: {h['prediction']}",
              f"- Result: {h['before'][0]} -> {h['after'][0]} tests passed; target test "
              f"{'now PASSES' if h['target_passed'] else 'still FAILS'}",
              f"- Conclusion: {h['conclusion']}", ""]
    d = final_design
    L += ["## Final prototype", "", f"*{d['one_line']}*", ""] + [f"{i}. {s}" for i, s in enumerate(d["how_it_works"], 1)]
    L += ["", f"- Chips: {d['chip_interface']}, coolant {d['coolant']} at {d['supply_temp_C']}C (+{d['delta_T_C']}C)",
          f"- Heat rejection: " + ", ".join(f"{m['method']} {({k: v for k, v in m.items() if k != 'method'}) or ''}"
                                            for m in d["heat_rejection"]),
          f"- Thermal storage: {d['thermal_storage_hours']} h, backup: {d['trim']}", "",
          "```json", json.dumps(d, indent=1), "```", ""]
    open_tests = [r for r in final if not r["passed"]]
    if open_tests:
        L += ["## Open problems", ""] + [f"- **{r['name']}**: {r['why']} (hint: {r['hint']})" for r in open_tests] + [""]
    L += ["## Next steps in the real world",
          "1. Check the key assumptions: chip coolant limits from the chip maker, real hourly weather, real equipment sizes.",
          "2. Search patents and papers for the closest existing idea named above.",
          "3. Model the hottest-day case in a proper tool (e.g., an engineering heat-transfer model).",
          "4. Build a desktop rig: a 100-500 W heater as the 'chip', a pump, and the proposed heat-rejection part.",
          "5. Show the report to a thermal or mechanical engineering professor.", "",
          "## Lab assumptions",
          f"- Coolant in loops {LAB.LOOP_LITRES_PER_KW} L/kW; ride-through needed {LAB.MIN_RIDE_THROUGH_MIN} min; "
          f"dry cooler footprint {LAB.DRY_COOLER_M2_PER_MW} m2/MW; electricity ${LAB.ELEC_PRICE_PER_MWH}/MWh; "
          "heat wave peak 50C (Phoenix record); synthetic weather from sites.json."]
    path.write_text("\n".join(L))


# ------------------------------------------------------------------ main

def main():
    p = argparse.ArgumentParser(description="Inventor's Workshop: paper -> choose -> lab -> report.")
    p.add_argument("--model", default="qwen2.5:7b")
    p.add_argument("--pages", type=int, default=6, help="concepts to sketch on paper (one per thinking method)")
    p.add_argument("--experiments", type=int, default=10, help="max lab experiments")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--mock", action="store_true")
    p.add_argument("--deep", action="store_true",
                   help="think in plain text before every page, choice and fix (about 2x slower, smarter)")
    p.add_argument("--no-preflight", action="store_true",
                   help="skip the pre-flight check against the lab record (to compare with/without)")
    args = p.parse_args()
    random.seed(args.seed)
    if args.mock:
        install_mock()

    kb = json.load(open(HERE / "knowledge.json"))
    sites = json.load(open(HERE / "sites.json"))
    sites.pop("_note", None)
    weathers = {s: physics.make_weather(sites[s], args.seed, s) for s in sites}
    print(dim("Weather: " + physics.weather_source(list(sites))))
    base = physics.evaluate(physics.BASELINES["zero_water_closed_loop"], sites, weathers)
    kb_text = INV.knowledge_brief(kb)
    out = HERE / ("workshop_mock" if args.mock else "workshop") / datetime.now().strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    INV.DEEP = args.deep
    INV.NUM_CTX = 12288 if args.deep else 8192
    INV.CALL_LOG = out / "calls.jsonl"
    if args.deep:
        print(dim("Deep thinking ON: the inventor reasons in plain text before every decision."))
    notes = Notebook(out / "notebook.json" if args.mock else HERE / "notebook.json")

    # STAGE 1
    print(bold("\nSTAGE 1 - Studying"))
    memory, n_past = load_memory(notes)
    print(dim("  " + memory.replace("\n", "\n  ")[:1500]))

    # STAGE 2
    print(bold("\nSTAGE 2 - Thinking on paper"))
    pages = []
    methods = THINKING_METHODS[:]
    for i in range(args.pages):
        m = methods[i % len(methods)]
        print(cyan(f"\n  Page {i + 1}: {m[0]}"))
        page = think(kb_text, memory, m, args.model)
        if not page:
            print(red("   (no usable page)"))
            continue
        page["design"] = physics.clean_design(page["design"])[0]
        page["napkin"] = LAB.napkin(page["design"], sites, weathers)
        pages.append(page)
        nk = page["napkin"]
        if page.get("deep_thinking"):
            print(dim("   thinking: " + " ".join(page["deep_thinking"].split())[:260] + "…"))
        print(f"   {bold(page['design']['name'])}: {page.get('key_insight', '')}")
        print(dim(f"   napkin: {nk['passed']}/{nk['total']} checks | " +
                  ", ".join(f"{k} hottest day {v['passive_hours_of_24']}/24 h passive" for k, v in nk["hottest_day"].items())))
        for v in nk["checks"].values():
            if not v["passed"]:
                print(yellow(f"   ✗ {v['why']}"))
    if not pages:
        sys.exit("No concepts produced. Try a bigger model.")

    # STAGE 3
    print(bold("\nSTAGE 3 - Choosing the idea to build"))
    chosen, why, refinement = choose(pages, memory, args.model)
    design = copy.deepcopy(pages[chosen]["design"])
    print(f"  Chose page {chosen + 1}: {bold(design['name'])}\n  {dim(why)}")
    novelty = INV.check_novelty(kb_text, design, args.model)
    print(dim(f"  novelty check: {novelty['novelty']}/10 (closest: {novelty['closest_existing']})"))

    # STAGE 3b - pre-flight check against its own lab record
    paper_design = copy.deepcopy(design)
    paper_results, _ = LAB.run_all(paper_design, sites, weathers, base)   # measured for the record only, never shown to the model
    paper_passed = sum(r["passed"] for r in paper_results)
    checks = []
    if not args.no_preflight:
        print(bold("\nSTAGE 3b - Pre-flight check against its own lab record"))
        try:
            design, checks = preflight(design, refinement, args.model)
        except Exception as ex:          # a bad answer must never stop the night's run
            print(red(f"   pre-flight skipped: {ex}"))
            design, checks = copy.deepcopy(paper_design), []
        for c in checks:
            ok = c.get("already_ok") in (True, "true", "True")
            print((green if ok else yellow)(f"   {'✓' if ok else '→'} {c.get('mistake', '')}: "
                                            f"{'already OK' if ok else c.get('change', '')}"))
        if not checks:
            print(dim("   (no lab record yet, or no usable answer)"))

    # STAGE 4
    print(bold("\nSTAGE 4 - Building and testing in the pilot data center"))
    results, ctx = LAB.run_all(design, sites, weathers, base)
    if checks:
        print(dim(f"  Pre-flight effect: the paper design would have passed {paper_passed}/10; "
                  f"after its own pre-flight check: {sum(r['passed'] for r in results)}/10"))
    initial = copy.deepcopy(results)
    initial_design = copy.deepcopy(design)
    replay_exps = []
    print(f"  First build: {sum(r['passed'] for r in results)}/{len(results)} tests passed")
    print_results(results)
    history, stuck = [], Counter()
    for n in range(1, args.experiments + 1):
        failing = [r for r in results if not r["passed"] and stuck[r["id"]] < 3]
        if not failing:
            break
        target = failing[0]
        print(cyan(f"\n  Experiment {n}: fixing '{target['name']}'"))
        exp = experiment(design, results, target, history, args.model)
        if not exp:
            stuck[target["id"]] += 1
            continue
        new_design = physics.clean_design(exp["design"])[0]
        new_results, new_ctx = LAB.run_all(new_design, sites, weathers, base)
        before, after = lab_score(results, ctx), lab_score(new_results, new_ctx)
        tgt_ok = next(r["passed"] for r in new_results if r["id"] == target["id"])
        broke = [r["name"] for r, o in zip(new_results, results) if o["passed"] and not r["passed"]]
        keep = after > before
        conclusion = ("CONFIRMED - change kept" if keep and tgt_ok else
                      "kept (overall better), but the target test still fails" if keep else
                      "REJECTED - change reverted" + (f"; it broke: {', '.join(broke)}" if broke else ""))
        if exp.get("deep_thinking"):
            print(dim("   thinking: " + " ".join(exp["deep_thinking"].split())[:220] + "…"))
        print(f"   hypothesis: {exp.get('hypothesis', '')}")
        print(f"   change: {exp.get('change', '')}")
        print((green if keep else red)(f"   result: {before[0]} -> {after[0]} tests passed; {conclusion}"))
        replay_exps.append({"n": n, "target_id": target["id"], "target": target["name"],
                            "thinking": exp.get("deep_thinking", ""), "call_id": exp.get("call_id"),
                            "hypothesis": str(exp.get("hypothesis", "")), "change": str(exp.get("change", "")),
                            "prediction": str(exp.get("prediction", "")), "design_before": copy.deepcopy(design),
                            "design_after": copy.deepcopy(new_design), "results_after": slim(new_results),
                            "kept": bool(keep), "target_passed": bool(tgt_ok), "broke": broke,
                            "before": before[0], "after": after[0], "conclusion": conclusion})
        history.append({"n": n, "target": target["name"], "hypothesis": str(exp.get("hypothesis", "")),
                        "change": str(exp.get("change", "")), "prediction": str(exp.get("prediction", "")),
                        "before": before, "after": after, "target_passed": tgt_ok, "conclusion": conclusion})
        if keep:
            design, results, ctx = new_design, new_results, new_ctx
            if tgt_ok:
                stuck[target["id"]] = 0
        if not tgt_ok:
            stuck[target["id"]] += 1
            if stuck[target["id"]] == 3:
                print(yellow(f"   3 experiments couldn't fix '{target['name']}'; marking it as an open problem"))

    passed = sum(r["passed"] for r in results)
    print(bold(f"\n  Final prototype {design['name']}: {passed}/{len(results)} tests passed"))
    print_results(results)

    # STAGE 5
    write_report(out / "lab_report.md", pages, chosen, why, refinement, initial, results, design, history,
                 novelty, args, n_past)
    best_lines = [l[2:] for l in memory.splitlines() if l.startswith("- ") and "physics" in l][:6]
    replay = {
        "version": 1, "created": datetime.now().isoformat(timespec="minutes"), "model": args.model,
        "mock": bool(args.mock),
        "study": {"past_designs": n_past, "best_past": best_lines,
                  "lessons": notes.lessons(6)},
        "pages": [{"method": p["thinking_method"], "thought_experiment": p.get("thought_experiment", ""),
                   "key_insight": p.get("key_insight", ""), "napkin_math": p.get("napkin_math", ""),
                   "deep_thinking": p.get("deep_thinking", ""), "call_id": p.get("call_id"),
                   "design": p["design"], "napkin": p["napkin"]} for p in pages],
        "choice": {"index": chosen, "why": why, "refinement": refinement, "novelty": novelty},
        "tests": [{"id": t, "name": nm} for t, nm, _ in LAB.TESTS],
        "preflight": {"checks": checks, "paper_design": paper_design, "paper_passed": paper_passed,
                      "paper_failed": [r["id"] for r in paper_results if not r["passed"]],
                      "built_passed": sum(r["passed"] for r in initial)},
        "initial": {"design": copy.deepcopy(initial_design), "results": slim(initial)},
        "experiments": replay_exps,
        "final": {"design": design, "results": slim(results)},
    }
    (out / "replay.json").write_text(json.dumps(replay, indent=1, default=str))
    (out / "prototype.json").write_text(json.dumps({"design": design, "tests": results, "experiments": history}, indent=1))
    if not args.mock:
        hist_path = HERE / "lab_history.json"
        hist = json.loads(hist_path.read_text()) if hist_path.exists() else []
        hist.append({"date": datetime.now().isoformat(timespec="minutes"), "name": design["name"], "passed": passed,
                     "total": len(results), "failed": [r["name"] for r in results if not r["passed"]], "design": design})
        hist_path.write_text(json.dumps(hist, indent=1))
        notes.record({"eval": ctx["eval"]})
    print(dim(f"\nLab report: {(out / 'lab_report.md').relative_to(HERE)}"))
    print(dim("3D replay:  python3 replay.py"))


if __name__ == "__main__":
    main()
