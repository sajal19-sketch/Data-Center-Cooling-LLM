#!/usr/bin/env python3
"""
Cooling Lab - an LLM inventor that designs data center cooling systems,
tests them in a physics simulator across 8 real-world climates, gets
attacked by a critic, and keeps revising until it finds a design that
beats today's best zero-water approach.

Roles (all local models via Ollama):
  Inventor  - proposes and revises designs as structured JSON
  Simulator - physics.py runs each design through a full simulated year per site
  Critic    - a skeptical engineer looks for real-world failure modes
  Novelty   - checks the idea against what already exists

Quick start:
    ollama pull qwen2.5:7b
    python3 inventor.py --mock            # test without models
    python3 inventor.py --rounds 6        # real run
"""

import argparse
import json
import os
import random
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import labtests
import physics
from notebook import Notebook, chip_limits_text

HERE = Path(__file__).resolve().parent
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
MOCK = False

USE_COLOR = sys.stdout.isatty()
def c(t, code): return f"\033[{code}m{t}\033[0m" if USE_COLOR else t
def bold(t): return c(t, "1")
def dim(t): return c(t, "2")
def green(t): return c(t, "32")
def red(t): return c(t, "31")
def yellow(t): return c(t, "33")
def cyan(t): return c(t, "36")


# ---------------------------------------------------------------- models

NUM_CTX = 8192          # raised to 12288 in deep mode (fits in 8 GB with a 7B model)
DEEP = False            # --deep: think in plain text first, then answer in JSON
THINK_TOKENS = 700      # max length of the thinking step
CALL_LOG = None         # path of a calls.jsonl file (prompts, thinking, answers) for training data
_call_n = 0


def chat(model, prompt, purpose, temperature=0.7, json_mode=True, max_tokens=None):
    if MOCK:
        return mock_reply(purpose)
    opts = {"temperature": temperature, "num_ctx": NUM_CTX}
    if max_tokens:
        opts["num_predict"] = max_tokens
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "stream": False, "options": opts}
    if json_mode:
        payload["format"] = "json"
    req = urllib.request.Request(OLLAMA_URL, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=1200) as r:
            return json.loads(r.read())["message"]["content"]
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        if "not found" in body.lower():
            sys.exit(f"Model '{model}' isn't downloaded. Run:  ollama pull {model}")
        sys.exit(f"Ollama error {e.code}: {body}")
    except urllib.error.URLError as e:
        sys.exit(f"Can't reach Ollama at {OLLAMA_URL}. Open the Ollama app.\n({e.reason})")


THINK_INSTRUCTION = (
    "\n\nIMPORTANT: do NOT write the JSON yet. First think out loud in plain sentences (about 150-300 words):\n"
    "1. What is the real bottleneck here? Name it.\n"
    "2. Do the rough numbers (temperatures, kW, m2, hours) for the hardest case.\n"
    "3. List 2-3 options and what could go wrong with each.\n"
    "4. Decide, and say why. Write only your thinking."
)


def deep_json(model, prompt, purpose, temperature):
    """Think first (plain text), then answer in JSON using that thinking.
    Returns (raw_json_text, thinking, call_id)."""
    global _call_n
    thinking = ""
    if DEEP:
        thinking = chat(model, prompt + THINK_INSTRUCTION, purpose + "_think", min(temperature + .1, 1.0),
                        json_mode=False, max_tokens=THINK_TOKENS).strip()
        final = (prompt + "\n\nYOUR OWN THINKING FROM A MOMENT AGO (build on it):\n" + thinking +
                 "\n\nNow reply with ONLY the JSON.")
    else:
        final = prompt
    raw = chat(model, final, purpose, temperature)
    _call_n += 1
    cid = f"{purpose}-{_call_n}-{random.randint(1000, 9999)}"
    if CALL_LOG:
        with open(CALL_LOG, "a") as fh:
            fh.write(json.dumps({"id": cid, "purpose": purpose, "prompt": prompt,
                                 "thinking": thinking, "answer": raw}) + "\n")
    return raw, thinking, cid


def parse_json(raw):
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        m = re.search(r"\{.*\}", raw or "", re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return None


def mock_reply(purpose):
    if purpose.endswith("_think"):
        return ("The bottleneck is the hottest afternoon: air at 46C is warmer than coolant. "
                "Storing 6 MWh and rejecting it at night needs about 0.6 MW of night capacity, so I'll "
                "add storage and size dry coolers for night air.")
    if purpose == "design":
        methods = random.sample(physics.METHODS, k=random.randint(1, 3))
        return json.dumps({
            "name": random.choice(["NightVault", "SkyLoop", "HeatBank", "ChipRiver", "CoolTide"]) + f"-{random.randint(1, 99)}",
            "one_line": "Mock design for testing the pipeline.",
            "how_it_works": ["Hot coolant leaves the chips.", "Passive systems reject heat.", "Storage covers hot hours."],
            "chip_interface": random.choice(["cold_plate", "in_chip_microfluidic", "single_phase_immersion"]),
            "coolant": "water-glycol", "fluorinated_fluid": False,
            "supply_temp_C": random.choice([35, 40, 45, 50]), "delta_T_C": random.choice([8, 12, 15]),
            "heat_rejection": [{"method": m, "oversize": 1.5, "area_m2_per_MW": 3000, "borehole_m_per_MW": 6000} for m in methods],
            "thermal_storage_hours": random.choice([0, 4, 8, 12]),
            "trim": random.choice(["chiller", "chiller", "evaporative", "none"]),
            "claimed_wue": 0.0, "claimed_pue": 1.05,
            "what_is_new": "Mock novelty statement.",
        })
    if purpose == "critic":
        return json.dumps({"flaws": [
            {"flaw": "Storage tank size is huge for a 100 MW site.", "severity": random.choice(["minor", "major"])},
            {"flaw": "Maintenance of buried pipes is hard.", "severity": "minor"}],
            "biggest_risk": "Space for storage.", "suggestion": "Use phase-change material to shrink storage."})
    if purpose == "novelty":
        return json.dumps({"novelty": random.randint(3, 9), "closest_existing": "Microsoft zero-water closed loop",
                           "what_is_actually_new": "Combination of storage and radiative panels."})
    return "{}"


# ---------------------------------------------------------------- knowledge

def knowledge_brief(kb):
    lines = ["WHAT EXISTS TODAY:"]
    for t in kb["technologies"]:
        lines.append(f"- {t['name']}: {t['how']} Water: {t['water']} Limits: {t['limits']}")
    lines.append("\nPROTOTYPES BEING TESTED:")
    for p in kb["prototypes"]:
        lines.append(f"- {p['name']}: {p['how']} Results: {p['results']} Problems: {p['open_problems']}")
    if kb.get("timeline"):
        lines.append("\nWHAT HAPPENED IN REAL LIFE (timeline):")
        lines += [f"- {e['year']}: {e['event']} Lesson: {e['lesson']}" for e in kb["timeline"]]
    if kb.get("what_worked"):
        lines.append("\nWHAT ACTUALLY WORKED:")
        lines += [f"- {w}" for w in kb["what_worked"]]
    lines.append("\nWHY IDEAS FAIL IN REAL LIFE:")
    lines += [f"- {w}" for w in kb["why_ideas_fail"]]
    lines.append("\nKEY FACTS:")
    lines += [f"- {f['fact']}" for f in kb["key_facts"]]
    return "\n".join(lines)


BUILDING_BLOCKS = """BUILDING BLOCKS THE SIMULATOR UNDERSTANDS (map your idea onto these):
chip_interface (how heat leaves the chips; max coolant supply temp the chips accept):
  air (27C, 40 kW racks), cold_plate (45C, 250 kW), single_phase_immersion (45C, 200 kW),
  two_phase_immersion (50C, 600 kW, usually PFAS fluid), in_chip_microfluidic (60C, 1000 kW, prototype only)
heat_rejection methods, used in the order you list them:
  dry_cooler {oversize: 0.5-4}  - radiators + fans, no water; coolant can only get to outdoor air temp + (6C / oversize)
  adiabatic_dry {oversize}      - dry cooler that sprays a little water only on hot hours
  evaporative                   - cooling tower, ~2 L water per kWh, cools to wet-bulb + 4C
  radiative_sky {area_m2_per_MW} - panels radiating to the sky, ~25-70 W/m2 + more if coolant is warm; limited land
  ground_loop {borehole_m_per_MW} - boreholes at ~40 W per metre to ground at site's average temperature
  water_body                    - sea/lake cooling, only where the site has one
  heat_reuse                    - sell heat to district heating; only where there is heat demand (cold places, winter)
thermal_storage_hours: 0-48     - tank/PCM charged by spare cooling at night, used on hot afternoons
trim: chiller | evaporative | none - backup when everything else isn't enough (chiller uses power, evaporative uses water, none risks overheating)
A HIGHER supply_temp_C makes free cooling work more hours, but chips set a maximum."""

SCHEMA = """Reply ONLY with JSON in exactly this shape:
{
  "name": "short catchy name",
  "one_line": "one sentence summary",
  "how_it_works": ["step 1", "step 2", "step 3"],
  "chip_interface": "air|cold_plate|single_phase_immersion|two_phase_immersion|in_chip_microfluidic",
  "coolant": "what fluid",
  "fluorinated_fluid": false,
  "supply_temp_C": 40,
  "delta_T_C": 12,
  "heat_rejection": [{"method": "dry_cooler", "oversize": 2.0}, {"method": "radiative_sky", "area_m2_per_MW": 3000}],
  "thermal_storage_hours": 6,
  "trim": "chiller",
  "claimed_wue": 0.0,
  "claimed_pue": 1.06,
  "what_is_new": "exactly what is new compared with everything that exists"
}"""

CREATIVE_PUSHES = [
    "Borrow an idea from another industry (power plants, cars, buildings, nature, spacecraft, desalination).",
    "Attack the hottest afternoon hours, when dry cooling fails and water is scarcest.",
    "Change WHEN heat is rejected: shift it in time.",
    "Change WHERE heat is rejected: put it somewhere other than the air around the building.",
    "Make the chips tolerate much hotter coolant so outdoor air is always cold enough.",
    "Turn waste heat into something useful so it doesn't need to be rejected at all.",
    "Design for Phoenix first: if it works there with zero water, it works anywhere.",
    "Combine two prototype technologies that nobody has combined yet.",
]


# ---------------------------------------------------------------- roles

HARD_LIMITS = (
    "HARD LIMITS (designs that break these overheat and score 0):\n"
    f"- supply_temp_C must not exceed the chip limit: {chip_limits_text()}.\n"
    "- If trim is 'none', the other methods must cover EVERY hour at EVERY site, including Phoenix "
    "and Singapore afternoons. If unsure, use trim 'chiller'.\n"
    "- water_body only works at sites with a sea or lake (Singapore, Dublin, Hamina)."
)


def invent(kb_text, targets, tried, push, model, notes=""):
    prompt = (
        "You are a world-class thermal engineer inventing a NEW data center cooling system.\n"
        "The goal: zero fresh water on site, lower energy than today's best zero-water design, "
        "works in every climate below including Phoenix in summer, supports 600 kW AI racks, "
        "and is genuinely new.\n\n"
        f"{kb_text}\n\n{BUILDING_BLOCKS}\n\n{HARD_LIMITS}\n\n"
        + (f"{notes}\n\n" if notes else "")
        + past_examples()
        + f"THE BAR TO BEAT (simulated over a full year in 8 climates):\n{targets}\n\n"
        f"IDEAS ALREADY TRIED (do something different):\n{tried or '- none yet'}\n\n"
        f"CREATIVE DIRECTION FOR THIS IDEA: {push}\n\n"
        "Think about physics: heat can only flow from hot to cold unless you spend energy.\n"
        f"{SCHEMA}"
    )
    return ask_design(prompt, model, temperature=0.95)


_examples_cache = None


def past_examples(n=2):
    """In-context learning: show the model its own best past designs (full JSON) with their scores."""
    global _examples_cache
    if _examples_cache is None:
        best, seen = [], set()
        rows = []
        for f in sorted(HERE.glob("runs/*/designs.jsonl")):
            for line in open(f):
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if e.get("eval", {}).get("summary", {}).get("sites_failed"):
                    continue
                rows.append(e)
        for e in sorted(rows, key=lambda e: -e.get("score", 0)):
            d = e["eval"]["design"]
            key = (d["chip_interface"], tuple(sorted(m["method"] for m in d["heat_rejection"])))
            if key in seen:
                continue
            seen.add(key)
            keep = {k: d[k] for k in ("name", "chip_interface", "coolant", "supply_temp_C", "delta_T_C",
                                      "heat_rejection", "thermal_storage_hours", "trim") if k in d}
            s = e["eval"]["summary"]
            best.append(f"- score {e.get('score')}, physics {s['physics_score']}, PUE {s['avg_pue']}, "
                        f"water {s['avg_wue_onsite']}: {json.dumps(keep)}")
            if len(best) == n:
                break
        _examples_cache = ("YOUR BEST PAST DESIGNS (learn what made them score well, then go beyond them):\n"
                           + "\n".join(best) + "\n\n") if best else ""
    return _examples_cache


def combine(kb_text, targets, a, b, model, notes=""):
    """Breed two strong designs: keep the strengths of both, fix their weaknesses."""
    def brief(e):
        s = e["eval"]["summary"]
        flaws = "; ".join(f["flaw"] for f in e.get("critic", {}).get("flaws", [])[:2])
        return (f"{json.dumps(e['eval']['design'])}\n  physics {s['physics_score']}, PUE {s['avg_pue']}, "
                f"water {s['avg_wue_onsite']}, failed sites {s['sites_failed'] or 'none'}. Critic: {flaws}")
    prompt = (
        "You are a world-class thermal engineer. Combine two of your strongest designs into ONE new design "
        "that keeps the best part of each and removes their weaknesses. Don't just stack everything together: "
        "every part must earn its place.\n\n"
        f"{kb_text}\n\n{BUILDING_BLOCKS}\n\n{HARD_LIMITS}\n\n" + (f"{notes}\n\n" if notes else "")
        + f"THE BAR TO BEAT:\n{targets}\n\nDESIGN A:\n{brief(a)}\n\nDESIGN B:\n{brief(b)}\n\n"
        "Give it a new name.\n" + SCHEMA
    )
    return ask_design(prompt, model, temperature=0.7)


def repair(raw, ev, model):
    """One quick fix attempt when the simulator says the design overheats."""
    prompt = (
        "Your data center cooling design FAILED the physics simulation:\n"
        + "\n".join(f"- {r}" for r in ev["summary"]["fail_reasons"]) + "\n"
        f"Failed at: {', '.join(ev['summary']['sites_failed'])}\n\n"
        f"{HARD_LIMITS}\n\n{BUILDING_BLOCKS}\n\n"
        f"YOUR DESIGN:\n{json.dumps(raw, indent=1)}\n\n"
        "Fix ONLY what's needed to stop the failure. Keep the idea, name and everything else.\n"
        f"{SCHEMA}"
    )
    return ask_design(prompt, model, temperature=0.3)


def revise(kb_text, targets, entry, model, notes=""):
    s = entry["eval"]["summary"]
    site_lines = []
    for sid, r in entry["eval"]["sites"].items():
        bits = [f"PUE {r['pue']}", f"water {r['wue_onsite_L_per_kWh']} L/kWh",
                f"chiller {r['chiller_hours']} h", f"overheat {r['overheat_hours']} h",
                f"passive {r['passive_hours_pct']}%"]
        issues = r["fails"] + r["flags"]
        site_lines.append(f"- {r['site']}: " + ", ".join(bits) + (" | " + "; ".join(issues) if issues else ""))
    critic = entry.get("critic") or {}
    flaws = "\n".join(f"- [{f.get('severity')}] {f.get('flaw')}" for f in critic.get("flaws", []))
    prompt = (
        "You are a world-class thermal engineer improving your data center cooling design.\n\n"
        f"{kb_text}\n\n{BUILDING_BLOCKS}\n\n{HARD_LIMITS}\n\n"
        + (f"{notes}\n\n" if notes else "")
        + f"THE BAR TO BEAT:\n{targets}\n\n"
        f"YOUR CURRENT DESIGN:\n{json.dumps(entry['eval']['design'], indent=1)}\n\n"
        f"SIMULATION RESULTS (physics score {s['physics_score']}/100, avg PUE {s['avg_pue']}, "
        f"avg on-site water {s['avg_wue_onsite']} L/kWh, worst peak overhead {s['worst_peak_overhead']}):\n"
        + "\n".join(site_lines) + "\n\n"
        + ("INPUT PROBLEMS: " + "; ".join(entry["eval"]["input_problems"]) + "\n" if entry["eval"]["input_problems"] else "")
        + ("WRONG CLAIMS: " + "; ".join(entry["eval"]["claim_notes"]) + "\n" if entry["eval"]["claim_notes"] else "")
        + f"\nCRITIC'S FLAWS:\n{flaws or '- none'}\nCRITIC'S SUGGESTION: {critic.get('suggestion', '')}\n"
        f"NOVELTY CHECK: {entry.get('novelty', {}).get('novelty', '?')}/10, closest existing: "
        f"{entry.get('novelty', {}).get('closest_existing', '?')}\n\n"
        + (f"\nPREVIOUS REVISIONS OF THIS DESIGN THAT DID NOT HELP:\n{entry.get('failed_tries_text')}\n"
           if entry.get("failed_tries_text") else "")
        + "\nFix the biggest problems first (failed sites, chiller hours in hot climates, water use, fatal flaws). "
        "Use the lab notebook: repeat changes that measurably helped, avoid ones that hurt. "
        "Make ONE or TWO focused changes, not a total rewrite. Keep the claimed numbers honest. "
        "You may rename it as a new version.\n"
        f"{SCHEMA}"
    )
    return ask_design(prompt, model, temperature=0.6)


def ask_design(prompt, model, temperature):
    for attempt in range(2):
        raw, thinking, cid = deep_json(model, prompt, "design", temperature)
        data = parse_json(raw)
        if isinstance(data, dict) and data.get("heat_rejection"):
            data["_call_id"], data["_thinking"] = cid, thinking
            return data
        prompt += "\n\nYour last reply was not valid JSON in the required shape. Reply with ONLY the JSON."
    return None


VERIFIED_FACTS = (
    "FACTS ALREADY VERIFIED - do NOT raise flaws that contradict these:\n"
    "- Zero on-site water is real and proven: Microsoft has used zero-water closed-loop designs in all new "
    "data centers since 2024, and Lefdal Mine runs near zero. A closed loop filled once uses no water.\n"
    "- The simulator measured this design's water use, PUE and hours of overheating for every site, "
    "using a full year of hourly weather (heat, humidity, clouds, night/day, land limits for panels). "
    "Those numbers are correct for this screening.\n"
    "- So: only call water, energy or weather a flaw if you quote a specific site number from the "
    "simulation results that shows it."
)

# Critic claims that the simulator already disproves (stops the 'zero water is unrealistic' loop).
CONTRADICTED = re.compile(
    r"(zero|0\.0|no)\b.{0,40}(water|wue).{0,40}(unrealistic|not realistic|impossible|unlikely|not achievable)"
    r"|(water|wue).{0,40}(unrealistic|not realistic|impossible|not achievable)"
    r"|unrealistic.{0,30}(water|wue)", re.I)


def criticize(kb_text, ev, model):
    d, s = ev["design"], ev["summary"]
    site_lines = "\n".join(
        f"- {r['site']}: PUE {r['pue']}, on-site water {r['wue_onsite_L_per_kWh']} L/kWh, chiller "
        f"{r['chiller_hours']} h, overheating {r['overheat_hours']} h"
        for r in ev["sites"].values())
    prompt = (
        "You are a skeptical senior data center engineer. Find the real-world reasons this cooling "
        "design would FAIL or never get built. Focus on what a heat-balance simulator CAN'T see: "
        "land and size at 100+ MW, cost, maintenance, leaks, reliability, supply chain, regulation, "
        "manufacturing maturity, and operators' fear of unproven tech.\n\n"
        f"{kb_text}\n\n{VERIFIED_FACTS}\n\nDESIGN:\n{json.dumps(d, indent=1)}\n\n"
        f"SIMULATION RESULTS:\n{site_lines}\nSummary: {json.dumps(s)}\n\n"
        "Severity: 'fatal' = physically can't work or can't legally/practically be built anywhere; "
        "'major' = serious redesign needed; 'minor' = fixable. Most designs have NO fatal flaw.\n"
        'Reply ONLY with JSON: {"flaws": [{"flaw": "...", "severity": "fatal|major|minor"}], '
        '"biggest_risk": "...", "suggestion": "the single most useful change"}'
    )
    data = parse_json(chat(model, prompt, "critic", 0.0)) or {}
    flaws, dropped = [], []
    for f in [f for f in data.get("flaws", []) if isinstance(f, dict)][:6]:
        f["severity"] = str(f.get("severity", "minor")).lower()
        if f["severity"] not in ("fatal", "major", "minor"):
            f["severity"] = "minor"
        text = str(f.get("flaw", ""))
        if s["avg_wue_onsite"] <= 0.05 and CONTRADICTED.search(text):
            dropped.append(text)            # disproved by the simulator
        else:
            flaws.append(f)
    return {"flaws": flaws, "biggest_risk": str(data.get("biggest_risk", "")),
            "suggestion": str(data.get("suggestion", "")), "dropped": dropped}


def check_novelty(kb_text, design, model):
    prompt = (
        "You judge whether a data center cooling idea is genuinely NEW. Be strict and use the whole scale. "
        "Most ideas score 3-6.\n"
        "ANCHORS:\n"
        "- 1-2: exists today. e.g. cold plates + dry coolers + chiller (Microsoft zero-water); cooling towers; "
        "seawater cooling (Google Hamina); heat to district heating (Meta Odense).\n"
        "- 3-4: known parts, ordinary combination. e.g. dry coolers + thermal storage tank; radiative panels "
        "helping a chiller (SkyCool pilots); hot-water cooling driving adsorption chillers (CoolMUC-2).\n"
        "- 5-6: known parts in an arrangement nobody has reported, with a clear reason it helps.\n"
        "- 7-8: a new mechanism or a new way of using one, not just a new combination.\n"
        "- 9-10: a new physical principle. Almost never given.\n"
        "Fancy names and marketing words don't count; judge the actual parts and how they work.\n\n"
        f"{kb_text}\n\nIDEA:\n{json.dumps(design, indent=1)}\n\n"
        'Reply ONLY with JSON: {"closest_existing": "...", "what_is_actually_new": "...", "novelty": 0-10}'
    )
    data = parse_json(chat(model, prompt, "novelty", 0.0)) or {}
    try:
        n = int(float(data.get("novelty", 0)))
    except (TypeError, ValueError):
        n = 0
    return {"novelty": max(0, min(10, n)), "closest_existing": str(data.get("closest_existing", "")),
            "what_is_actually_new": str(data.get("what_is_actually_new", ""))}


# ---------------------------------------------------------------- scoring

def total_score(entry):
    s = entry["eval"]["summary"]
    nov = entry.get("novelty", {}).get("novelty", 0)
    fatal = sum(1 for f in entry.get("critic", {}).get("flaws", []) if f["severity"] == "fatal")
    major = sum(1 for f in entry.get("critic", {}).get("flaws", []) if f["severity"] == "major")
    score = 0.8 * s["physics_score"] + 2.0 * nov - 15 * fatal - 4 * major
    return round(max(score, 0), 1)


def is_breakthrough(entry, base):
    s = entry["eval"]["summary"]
    zw = base["zero_water_closed_loop"]["summary"]
    reasons = []
    if s["sites_failed"]:
        reasons.append("fails at: " + ", ".join(s["sites_failed"]))
    if s["avg_wue_onsite"] > 0.05:
        reasons.append(f"uses {s['avg_wue_onsite']} L/kWh water (target <= 0.05)")
    if s["avg_pue"] > zw["avg_pue"]:
        reasons.append(f"PUE {s['avg_pue']} not better than zero-water baseline {zw['avg_pue']}")
    if s["avg_water_cooling"] > 0.9 * zw["avg_water_cooling"]:
        reasons.append(f"cooling-related water {s['avg_water_cooling']} not 10% below baseline {zw['avg_water_cooling']}")
    if s["worst_peak_overhead"] > zw["worst_peak_overhead"]:
        reasons.append(f"worst-hour power {s['worst_peak_overhead']} above baseline {zw['worst_peak_overhead']}")
    if s["rack_kW_supported"] < physics.TARGET_RACK_KW:
        reasons.append(f"supports {s['rack_kW_supported']} kW racks (target {physics.TARGET_RACK_KW})")
    if entry.get("novelty", {}).get("novelty", 0) < 7:
        reasons.append(f"novelty {entry.get('novelty', {}).get('novelty', 0)}/10 (target >= 7)")
    if any(f["severity"] == "fatal" for f in entry.get("critic", {}).get("flaws", [])):
        reasons.append("critic found a fatal flaw")
    eco = labtests.t_economics(entry["eval"]["design"], {"eval": entry["eval"], "base": {"summary": zw}})
    if not eco["passed"]:
        reasons.append("doesn't pay off: " + eco["why"])
    return not reasons, reasons


# ---------------------------------------------------------------- reporting

def fmt_targets(base):
    lines = []
    for b in base.values():
        s = b["summary"]
        lines.append(f"- {b['design']['name']}: PUE {s['avg_pue']}, on-site water {s['avg_wue_onsite']} L/kWh, "
                     f"total water incl. power plants {s['avg_water_total']} L/kWh, worst-hour overhead "
                     f"{s['worst_peak_overhead']}, physics score {s['physics_score']}")
    zw = base["zero_water_closed_loop"]["summary"]
    lines.append(f"Cooling-related water = on-site water + water at power plants for the cooling energy "
                 f"(PUE-1). Zero-water baseline: {zw['avg_water_cooling']} L/kWh.")
    lines.append("To win: 0 fresh water on site, PUE better than the zero-water design, cooling-related water "
                 "at least 10% lower, no failed sites, 600 kW racks, novelty >= 7/10, no fatal flaws, AND the "
                 "extra build cost must pay back from energy savings within 10 years. Bigger fan coolers alone "
                 "lower PUE a little but cost more than they save.")
    return "\n".join(lines)


def print_entry(entry, base):
    s = entry["eval"]["summary"]
    d = entry["eval"]["design"]
    zw = base["zero_water_closed_loop"]["summary"]
    print(f"  {bold(d['name'])} - {d['one_line']}")
    print(f"    physics {s['physics_score']}/100 | PUE {s['avg_pue']} (base {zw['avg_pue']}) | "
          f"water {s['avg_wue_onsite']} L/kWh | cooling-water {s['avg_water_cooling']} (base {zw['avg_water_cooling']}) | "
          f"novelty {entry['novelty']['novelty']}/10 | {cyan('TOTAL ' + str(entry['score']))}")
    if entry.get("repaired"):
        print(green("    ⟲ auto-repaired after failing the simulation"))
    if s["sites_failed"]:
        print(red(f"    ✗ fails at: {', '.join(s['sites_failed'])}"))
        for r in s.get("fail_reasons", [])[:2]:
            print(red(f"      why: {r}"))
    for f in entry["critic"]["flaws"][:3]:
        col = red if f["severity"] == "fatal" else yellow if f["severity"] == "major" else dim
        print(col(f"    - [{f['severity']}] {f['flaw']}"))
    if entry["critic"].get("dropped"):
        print(dim(f"    (ignored {len(entry['critic']['dropped'])} critic claim(s) the simulation disproves)"))


def signature(entry):
    """Rough 'idea family' so the top list isn't 5 versions of one design."""
    d = entry["eval"]["design"]
    return (d["chip_interface"], tuple(sorted({m["method"] for m in d["heat_rejection"]})),
            d["trim"], d["thermal_storage_hours"] > 0)


def top_distinct(entries, winners, n):
    ranked = sorted(winners, key=lambda e: -e["score"]) + \
             sorted([e for e in entries if e not in winners], key=lambda e: -e["score"])
    out, seen = [], set()
    for e in ranked:
        sig = signature(e)
        if sig not in seen:
            out.append(e)
            seen.add(sig)
        if len(out) == n:
            break
    return out


def distinct_parents(pool, k):
    out, seen = [], set()
    for e in pool:
        if signature(e) not in seen:
            out.append(e)
            seen.add(signature(e))
        if len(out) == k:
            break
    return out


def learning_summary(all_entries):
    """Did revisions actually improve on their parents? Did the best design keep improving?"""
    rev = [e for e in all_entries if e.get("parent_physics") is not None]
    out = {"designs": len(all_entries), "revisions": len(rev)}
    if rev:
        d = [e["eval"]["summary"]["physics_score"] - e["parent_physics"] for e in rev]
        out["revisions_better"] = sum(x > 0.5 for x in d)
        out["revisions_worse"] = sum(x < -0.5 for x in d)
        out["avg_physics_change"] = round(sum(d) / len(d), 1)
    out["repaired"] = sum(1 for e in all_entries if e.get("repaired"))
    out["failed_sites"] = sum(1 for e in all_entries if e["eval"]["summary"]["sites_failed"])
    best, curve = -1, []
    for i, e in enumerate(all_entries, 1):
        if e["score"] > best:
            best = e["score"]
            curve.append((i, e["eval"]["design"]["name"], e["score"]))
    out["best_curve"] = curve
    n = len(all_entries)
    if n >= 8:
        q = n // 4
        out["quarters"] = [round(sum(e["eval"]["summary"]["physics_score"] for e in all_entries[i*q:(i+1)*q]) / q, 1)
                           for i in range(4)]
    return out


def write_report(path, best, base, all_entries, args, breakthrough, notes=None):
    L = [f"# Cooling Lab report", "",
         f"Run: {datetime.now():%Y-%m-%d %H:%M} | model {args.model} | rounds {args.rounds} | "
         f"designs tested {len(all_entries)}", "",
         "> Screening results from a simplified physics model and AI reviewers. A promising design here is a "
         "hypothesis to investigate, not proof that it works. Real validation needs detailed thermal modelling, "
         "lab tests, and a pilot.", ""]
    L.append("## Result")
    L.append("**Breakthrough found.**" if breakthrough else
             "No design met every breakthrough target. Best candidates below, with what's still missing.")
    L.append("")
    L.append("## Baselines (what exists today)")
    L.append("| Design | PUE | On-site water L/kWh | Total water L/kWh | Worst-hour overhead | Score |")
    L.append("|---|---|---|---|---|---|")
    for b in base.values():
        s = b["summary"]
        L.append(f"| {b['design']['name']} | {s['avg_pue']} | {s['avg_wue_onsite']} | {s['avg_water_total']} | "
                 f"{s['worst_peak_overhead']} | {s['physics_score']} |")
    L.append("")
    for i, e in enumerate(best[:args.top], 1):
        d, s = e["eval"]["design"], e["eval"]["summary"]
        ok, reasons = is_breakthrough(e, base)
        L += [f"## #{i}: {d['name']} (total score {e['score']})", "", f"*{d['one_line']}*", ""]
        L += [f"{n}. {step}" for n, step in enumerate(d["how_it_works"], 1)]
        L += ["", f"**What's new:** {d['what_is_new']}", "",
              f"**Novelty check:** {e['novelty']['novelty']}/10. Closest existing: {e['novelty']['closest_existing']}. "
              f"{e['novelty']['what_is_actually_new']}", "",
              f"**Setup:** {d['chip_interface']}, coolant {d['coolant']} at {d['supply_temp_C']}C "
              f"(+{d['delta_T_C']}C), rejection: " +
              ", ".join(m["method"] for m in d["heat_rejection"]) +
              f", storage {d['thermal_storage_hours']} h, backup: {d['trim']}", "",
              "| Site | PUE | Water L/kWh | Total water | Chiller hours | Passive % | Score | Issues |",
              "|---|---|---|---|---|---|---|---|"]
        for sid, r in e["eval"]["sites"].items():
            issues = "; ".join(r["fails"] + r["flags"])[:160]
            L.append(f"| {r['site']} | {r['pue']} | {r['wue_onsite_L_per_kWh']} | {r['water_total_L_per_kWh']} | "
                     f"{r['chiller_hours']} | {r['passive_hours_pct']} | {e['eval']['site_scores'][sid]} | {issues} |")
        L += ["", "**Critic:**"] + [f"- [{f['severity']}] {f['flaw']}" for f in e["critic"]["flaws"]]
        L += [f"- Biggest risk: {e['critic']['biggest_risk']}", f"- Suggestion: {e['critic']['suggestion']}", ""]
        L.append("**Breakthrough check:** " + ("passed every target." if ok else "missing: " + "; ".join(reasons)))
        L.append("")
    ls = learning_summary(all_entries)
    L += ["## How the agent learned", ""]
    if ls.get("revisions"):
        L.append(f"- Revisions that beat their parent's physics score: {ls['revisions_better']}/{ls['revisions']} "
                 f"(worse: {ls['revisions_worse']}, average change {ls['avg_physics_change']:+})")
    L.append(f"- Designs auto-repaired after failing the simulation: {ls['repaired']}; "
             f"designs that still failed a site: {ls['failed_sites']}")
    if ls.get("quarters"):
        L.append(f"- Average physics score by quarter of the run: {' -> '.join(map(str, ls['quarters']))}")
    L.append("- New best design found at: " + ", ".join(f"#{i} {n} ({s})" for i, n, s in ls["best_curve"]))
    if notes:
        L += ["", "**Lab notebook lessons (measured, not written by the LLM):**"] + \
             [f"- {l}" for l in notes.lessons(15)] + [""]
    L += ["## How to take the best idea further",
          "1. Check every number against real data for one site (hourly weather, real chip coolant limits).",
          "2. Search patents and papers for the 'closest existing' idea to confirm it's actually new.",
          "3. Ask a thermal engineering professor to review the top design.",
          "4. Build a desktop model: a heater block, a pump, and the proposed rejection method.", "",
          "## Knowledge sources"] + [f"- {u}" for u in json.load(open(HERE / 'knowledge.json'))["sources"]]
    path.write_text("\n".join(L))


# ---------------------------------------------------------------- main

def main():
    global MOCK
    p = argparse.ArgumentParser(description="Cooling Lab: LLM inventor + physics simulator + critics.")
    p.add_argument("--model", default="qwen2.5:7b", help="inventor model")
    p.add_argument("--critic-model", help="critic + novelty model (default: same)")
    p.add_argument("--rounds", type=int, default=6)
    p.add_argument("--population", type=int, default=4, help="new ideas in round 1")
    p.add_argument("--keep", type=int, default=2, help="best designs revised each round")
    p.add_argument("--fresh", type=int, default=1, help="brand-new ideas added each later round")
    p.add_argument("--sites", help="comma list of site ids (default: all)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--mock", action="store_true", help="fake models, to test without Ollama")
    p.add_argument("--baselines-only", action="store_true", help="just print today's designs per site")
    p.add_argument("--designs", type=int, default=0,
                   help="total designs to test (e.g. 200); overrides --rounds")
    p.add_argument("--top", type=int, default=5, help="how many different designs in the final report")
    p.add_argument("--max-tries", type=int, default=4,
                   help="revisions of one design before it's retired (stops endless tweaking)")
    p.add_argument("--no-repair", action="store_true", help="don't auto-repair designs that fail the simulation")
    p.add_argument("--notebook", default="notebook.json",
                   help="lab notebook file; lessons carry over between runs")
    p.add_argument("--fresh-notebook", action="store_true", help="start the lab notebook from scratch")
    p.add_argument("--deep", action="store_true",
                   help="think in plain text before every design (about 2x slower, better ideas)")
    p.add_argument("--combine", type=int, default=1, help="ideas per round made by combining the two best designs")
    p.add_argument("--keep-going", action="store_true",
                   help="don't stop at the first breakthrough; keep searching until the budget is used")
    args = p.parse_args()
    MOCK = args.mock
    args.critic_model = args.critic_model or args.model
    random.seed(args.seed)

    kb = json.load(open(HERE / "knowledge.json"))
    sites = json.load(open(HERE / "sites.json"))
    sites.pop("_note", None)
    if args.sites:
        sites = {k: sites[k] for k in args.sites.split(",")}
    weathers = {sid: physics.make_weather(sites[sid], args.seed, sid) for sid in sites}
    print(dim("Weather: " + physics.weather_source(list(sites))))
    kb_text = knowledge_brief(kb)

    base = {k: physics.evaluate(v, sites, weathers) for k, v in physics.BASELINES.items()}
    print(bold("\nCooling Lab") + dim(f"  model={args.model}  critic={args.critic_model}  "
                                   f"sites={len(sites)}{'  [MOCK]' if MOCK else ''}"))
    print(bold("\nBaselines:"))
    for b in base.values():
        s = b["summary"]
        print(f"  {b['design']['name']}: PUE {s['avg_pue']}, water {s['avg_wue_onsite']} L/kWh, "
              f"total {s['avg_water_total']}, physics {s['physics_score']}")
        if args.baselines_only:
            for r in b["sites"].values():
                print(dim(f"    {r['site']}: PUE {r['pue']}, water {r['wue_onsite_L_per_kWh']}, "
                          f"chiller {r['chiller_hours']} h, passive {r['passive_hours_pct']}%"))
    if args.baselines_only:
        return
    targets = fmt_targets(base)

    out_dir = HERE / ("runs_mock" if args.mock else "runs") / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    nb_path = Path(args.notebook) if Path(args.notebook).is_absolute() else HERE / args.notebook
    if args.mock:
        nb_path = out_dir / "notebook.json"           # don't pollute the real notebook with fake data
    if args.fresh_notebook and nb_path.exists():
        nb_path.unlink()
    notes = Notebook(nb_path)
    if notes.data["designs_seen"]:
        print(dim(f"\nLab notebook loaded: {notes.data['designs_seen']} past designs, "
                  f"{len(notes.lessons())} lessons"))
    all_entries, pool = [], []
    kind_now = ["invent"]
    global DEEP, NUM_CTX, CALL_LOG
    DEEP = args.deep
    NUM_CTX = 12288 if args.deep else 8192
    CALL_LOG = out_dir / "calls.jsonl"
    if DEEP:
        print(dim("Deep thinking ON: the inventor reasons in plain text before every design (slower, smarter)."))
    pushes = CREATIVE_PUSHES[:]
    random.shuffle(pushes)

    def tried_list():
        best_first = sorted(all_entries, key=lambda e: -e["score"])[:12]
        return "\n".join(f"- {e['eval']['design']['name']} (score {e['score']}): {e['eval']['design']['one_line']}"
                         for e in best_first)

    def assess(raw, round_no, parent=None):
        if not raw:
            print(red("  (model didn't return a usable design)"))
            return None
        ev = physics.evaluate(raw, sites, weathers)
        repaired = False
        src = raw
        if ev["summary"]["sites_failed"] and not args.no_repair:
            print(dim("  failed the simulation; asking the inventor to repair it..."))
            fixed = repair(raw, ev, args.model)
            if fixed:
                ev2 = physics.evaluate(fixed, sites, weathers)
                notes.record({"eval": ev})                       # remember the failure too
                if len(ev2["summary"]["sites_failed"]) < len(ev["summary"]["sites_failed"]):
                    ev, repaired, src = ev2, True, fixed
        entry = {"round": round_no, "parent": parent["eval"]["design"]["name"] if parent else None,
                 "eval": ev, "repaired": repaired, "tries": 0, "failed_tries": [],
                 "call_id": src.get("_call_id"), "thinking": src.get("_thinking", ""), "kind": kind_now[0]}
        entry["critic"] = criticize(kb_text, ev, args.critic_model)
        entry["novelty"] = check_novelty(kb_text, ev["design"], args.critic_model)
        entry["score"] = total_score(entry)
        if parent is not None:
            entry["parent_physics"] = parent["eval"]["summary"]["physics_score"]
            entry["parent_score"] = parent["score"]
        notes.record(entry, parent)
        all_entries.append(entry)
        with open(out_dir / "designs.jsonl", "a") as fh:
            fh.write(json.dumps({k: v for k, v in entry.items() if k != "failed_tries"}) + "\n")
        print_entry(entry, base)
        if parent is not None:
            dp = ev["summary"]["physics_score"] - parent["eval"]["summary"]["physics_score"]
            print((green if dp > 0.5 else red if dp < -0.5 else dim)(
                f"    vs parent {parent['eval']['design']['name']}: physics {dp:+.1f}"))
        return entry

    winners = []
    budget = args.designs or 10**9
    max_rounds = 10**6 if args.designs else args.rounds
    best_score, stale = -1, 0

    def save_results():
        ranked = top_distinct(all_entries, winners, args.top)
        (out_dir / "best.json").write_text(json.dumps(ranked, indent=2))
        write_report(out_dir / "report.md", ranked, base, all_entries, args, bool(winners), notes)

    rnd = 0
    while rnd < max_rounds and len(all_entries) < budget:
        rnd += 1
        left = budget - len(all_entries)
        label = f"{len(all_entries)}/{args.designs} designs" if args.designs else f"{rnd}/{args.rounds}"
        print(bold(f"\n=== Round {rnd} ({label}) ==="))
        new = []
        if rnd == 1:
            jobs = [("invent", pushes[i % len(pushes)]) for i in range(args.population)]
        else:
            fresh = args.fresh + (2 if stale >= 4 else 0)       # stuck? explore more
            parents = distinct_parents([e for e in pool if e["tries"] < args.max_tries], args.keep)
            jobs = [("revise", p) for p in parents] + [("invent", random.choice(pushes)) for _ in range(fresh)]
            pairs = distinct_parents(pool, 2)
            if args.combine and len(pairs) == 2:
                jobs += [("combine", (pairs[0], pairs[1]))] * args.combine
        if not jobs:
            jobs = [("invent", random.choice(pushes))]
        for kind, x in jobs[:left]:
            kind_now[0] = kind
            if kind == "combine":
                a, b = x
                print(dim(f"\n Combining {a['eval']['design']['name']} + {b['eval']['design']['name']}"))
                e = assess(combine(kb_text, targets, a, b, args.model, notes.as_prompt()), rnd)
            elif kind == "invent":
                print(dim(f"\n Inventing ({x})"))
                e = assess(invent(kb_text, targets, tried_list(), x, args.model, notes.as_prompt()), rnd)
            else:
                print(dim(f"\n Revising {x['eval']['design']['name']} (try {x['tries'] + 1}/{args.max_tries})"))
                x["failed_tries_text"] = "\n".join(x["failed_tries"][-3:])
                e = assess(revise(kb_text, targets, x, args.model, notes.as_prompt()), rnd, x)
                x["tries"] += 1
                if e and e["eval"]["summary"]["physics_score"] <= x["eval"]["summary"]["physics_score"] + 0.5:
                    x["failed_tries"].append(f"- {e['eval']['design']['one_line']} -> physics "
                                             f"{e['eval']['summary']['physics_score']} (no better)")
                if x["tries"] >= args.max_tries:
                    print(dim(f"  retiring {x['eval']['design']['name']} after {args.max_tries} revisions; exploring elsewhere"))
            if e:
                new.append(e)

        pool = sorted(pool + new, key=lambda e: -e["score"])[:30]
        for e in new:
            if is_breakthrough(e, base)[0]:
                winners.append(e)
                print(green(bold(f"\n★ BREAKTHROUGH candidate: {e['eval']['design']['name']}")))
        if pool:
            top = pool[0]
            ok, reasons = is_breakthrough(top, base)
            print(bold(f"\n Best so far: {top['eval']['design']['name']} ({top['score']})")
                  + dim(f"  | designs tested: {len(all_entries)}  breakthroughs: {len(winners)}"))
            if not ok:
                print(dim("  still missing: " + "; ".join(reasons)))
            stale = 0 if top["score"] > best_score else stale + 1
            best_score = max(best_score, top["score"])
        save_results()                                        # safe to stop any time
        if winners and not args.keep_going:
            break

    save_results()
    print(dim(f"\nReport (top {args.top}): {(out_dir / 'report.md').relative_to(HERE)}"))
    print(dim(f"All designs: {(out_dir / 'designs.jsonl').relative_to(HERE)}"))


if __name__ == "__main__":
    main()
