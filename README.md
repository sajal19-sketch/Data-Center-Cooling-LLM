# Data Center Cooling LLM: an AI inventor on an 8 GB MacBook Air

A free, local 7B language model (qwen2.5 via Ollama) that invents zero-water cooling systems for AI data centers. It tests every idea in a physics simulator against a full year of hourly weather in 8 cities, builds the best idea in a virtual 1 MW pilot data center, runs 10 engineering tests, and fixes failures one experiment at a time, like a scientist. It ran unattended for 3 nights (26 cycles).

![The AI's real prototype, SkyDryPhoenixMax, in the 3D lab replay](docs/images/prototype_3d.jpg)

> **Video (2:43):** 

https://github.com/user-attachments/assets/cc89b456-5972-4537-b989-1d0f9b43ddff



## Why

- Many data centers cool down by evaporating water: about **2 L per kWh** of computing.
- In early 2026, about **$130 billion** of U.S. data center projects were blocked or delayed, with water among the concerns.
- Zero-water designs exist, but they use more electricity on hot days, and next-gen AI racks are heading to **600 kW**.

Question: can a small, free AI, running on a laptop, invent something better on its own?

## How it works

![Pipeline](docs/images/pipeline.jpg)

1. **Study.** A knowledge base of real cooling systems and prototypes (2011-2027), why past ideas failed, and every earlier result.
2. **Invent.** The model proposes designs as structured JSON (chip cooling, heat rejection, storage, backup).
3. **Simulate.** A physics model runs each design through 8,760 hours of weather in 8 climates, from 46C Phoenix to -14C Finland: PUE, water use, chiller hours, overheating, land and cost.
4. **Criticize.** A critic and a novelty judge (also LLM calls) attack the design; the inventor revises.
5. **Inventor's Workshop.** It thinks on paper first (first principles, thought experiments, mental prototypes), then builds its best idea in a virtual 1 MW pilot data center and runs **10 tests**: commissioning, 600 kW racks, full year, 50C heat wave, humid heat, equipment failure, power trip, winter freeze, 100 MW scale-up, and cost/payback.
6. **Experiments.** For each failed test: one hypothesis, one change, re-run all 10 tests, keep the change only if things got better.
7. **Autopilot.** Runs the whole loop overnight and tracks whether it improves.

![Workshop](docs/images/workshop.jpg)

## Results (3 nights, 26 cycles)

![Results](docs/images/results.jpg)

| | Night 1 | Night 2 | Night 3 | Night 3, test bug fixed |
|---|---|---|---|---|
| First build, before any fixes (avg tests passed / 10) | 6.9 | 7.2 | 7.6 | **8.6** |
| Worst first build | 4 | 6 | 7 | 8 |
| Final prototype (avg / 10) | 8.9 | 9.0 | 9.0 | 9.0 |

- **Within each session it learns reliably:** the experiments raised every prototype to 9/10.
- **Across nights, its first designs improved** (6.9 -> 7.2 -> 7.6) as its lab record and notebook grew. With about 9 cycles per night this is a trend, not statistical proof.
- **Nothing passes all 10.** A brute-force check of 576 designs found the same ceiling (9/10). The one test nothing passes is **cost**: cold plates pay back but can't cool 600 kW racks; in-chip cooling handles 600 kW but never pays back. That trade-off is the real open problem.

Details: [RESULTS.md](RESULTS.md)

## What went wrong (and what I learned)

| Problem I found | Fix |
|---|---|
| Agent Lab: the agent's self-written lessons made it worse (mistakes 2% -> 10%) | Lessons now come from measured results, not the model's opinion |
| The critic called zero-water cooling "unrealistic" 134 times | Gave it verified facts and filtered claims the simulator disproves |
| One of my targets needed a PUE below 1.0 (impossible) | Fixed the target |
| Only 3 of 86 revisions beat the original | Lab notebook from measured data, retire stuck designs |
| **Every first build on night 3 "failed" the freeze test** | **The bug was in my test** (below) |

![The twist](docs/images/twist.jpg)

The freeze test only looked for antifreeze words in the coolant name, so the AI's *water-free organic fluid* was treated as plain water. The AI's own pre-flight check said "Winter freeze: already OK", and it was right. Fixed in `labtests.py`; `rescore.py` re-scores all past sessions. Lesson: **test your tests.**

## Try it

Needs Python 3.10+ (standard library only) and [Ollama](https://ollama.com).

```
ollama pull qwen2.5:7b
git clone https://github.com/sajal19-sketch/Data-Center-Cooling-LLM.git
cd Data-Center-Cooling-LLM
python3 replay.py --showcase              # 3D replay of a real overnight session (no model needed)
python3 workshop.py --mock                # test the pipeline without a model
python3 weather.py                        # optional: real hourly weather (Open-Meteo)
caffeinate -i python3 autopilot.py --hours 8   # overnight run (macOS)
```

## Project structure

| Path | What it is |
|---|---|
| `physics.py` | Screening simulator: heat balance, wet-bulb, chillers, dry coolers, sky panels, ground loops, storage, water, land |
| `inventor.py` | Inventor, critic and novelty loop (JSON designs, deep thinking mode) |
| `workshop.py` | Inventor's Workshop: study, paper, choose, pre-flight check, lab experiments, report |
| `labtests.py` | The 10 pilot data center tests |
| `notebook.py` | Lab notebook: lessons from measured results |
| `autopilot.py` | Overnight loop + progress report |
| `rescore.py` | Re-scores past sessions after the freeze-test fix |
| `export_training.py` | Turns good decisions into a fine-tuning dataset (MLX chat format) |
| `weather.py` | Downloads real hourly weather for the 8 sites |
| `replay.py`, `viewer/` | 3D lab replay (three.js) with story mode and live weather |
| `agent-lab/` | Step 1: Agent Lab, testing how an LLM agent learns from mistakes |
| `knowledge.json`, `sites.json` | Knowledge base with sources, and the 8 climates |

## Honest limits

This is a **screening simulation**, not a proven invention. It uses standard formulas, approximate prices and simplified equipment; the critic and novelty judge are LLMs and can be wrong. A "breakthrough" here means a hypothesis worth checking with real engineers and data.

## Built with

Python, Ollama, qwen2.5 7B, three.js, Open-Meteo. Built by Sajal Patel.

---

## Full guide: Cooling Lab

A local LLM invents data center cooling systems, tests them in a physics simulator across 8 real-world climates, gets attacked by a critic, and keeps revising until it finds a design that beats today's best zero-water approach.

### The problem

- Cooling towers evaporate about **2 L of water per kWh**. A typical 1 MW site uses over 6.8 million gallons a year.
- In early 2026, **75 US data center projects worth about $130 billion** were blocked or delayed, with power costs and cooling water among the reasons.
- Zero-water designs (like Microsoft's, used in all its new designs since Aug 2024) avoid water but need chillers on hot days. That uses more electricity, and **about three-quarters of data center water use is actually at power plants**.
- AI racks are heading from about 120 kW to **600 kW** (Nvidia Kyber, 2H 2027).

Sources are in `knowledge.json`.

### How it works

```
             knowledge.json (what exists, prototypes, why ideas fail)
                              │
 Inventor (LLM) ──design JSON──▶ Physics simulator ──▶ 8 climates × 8,760 hours
       ▲                              │                 (Phoenix, Dallas, Ashburn,
       │                              ▼                  Querétaro, Santiago,
       │                        Critic (LLM)             Singapore, Dublin, Hamina)
       │                        Novelty check (LLM)
       │                              │
       └────── feedback: failed sites, chiller hours, flaws, novelty ◀─┘
```

Each round, the best designs are revised and one brand-new idea is added. It stops early if a design passes every **breakthrough target**:

- Zero fresh water on site (≤ 0.05 L/kWh)
- Lower PUE than the zero-water baseline
- Cooling-related water (on-site + power-plant water for cooling energy) at least 10% below the zero-water baseline
- Worst-hour power no higher than the baseline (grid stress on hot afternoons)
- No failed sites (no overheating, chips within coolant limits)
- Supports 600 kW racks
- Novelty ≥ 7/10, and no fatal flaws found by the critic

### Setup

```
ollama pull qwen2.5:7b
cd cooling-lab
python3 inventor.py --baselines-only    # see today's designs in each climate
python3 inventor.py --mock --rounds 2   # test the pipeline without a model
python3 inventor.py --rounds 6          # real run
caffeinate -i python3 inventor.py --designs 200 --keep-going --top 5   # overnight
```

The report and `best.json` are saved after every round, so you can stop it (Ctrl+C) at any time and still have results. If the best score stops improving for 4 rounds, it automatically adds more brand-new ideas to explore.

`llama3.2` (3B) is usually too small to write valid designs. Use `qwen2.5:7b` or larger. A bigger model is a good choice for `--critic-model`.

| Option | What it does |
|---|---|
| `--designs 200` | Test exactly this many designs in total (overrides `--rounds`) |
| `--top 5` | How many *different* designs go in the report (default 5) |
| `--keep-going` | Don't stop at the first breakthrough; use the whole budget |
| `--rounds 6` | How many improve-and-test rounds (if `--designs` isn't set) |
| `--population 4` | Ideas in round 1 |
| `--keep 2` | Best designs revised each round |
| `--fresh 1` | New ideas added each later round |
| `--sites phoenix,singapore` | Test only some climates (faster) |
| `--critic-model` | A different model for critic and novelty |

### How it learns (v2)

- **Lab notebook (`notebook.json`)**: after every design, measured facts are recorded: which changes improved the physics score, which features score well, and which mistakes made designs fail. The top lessons go into every prompt. Lessons come from simulator numbers, not from the LLM, so it can't teach itself a wrong rule. The notebook carries over between runs; use `--fresh-notebook` to reset.
- **Auto-repair**: if a design overheats in the simulation, the inventor gets one chance to fix it before the critic sees it.
- **Retiring designs**: after `--max-tries` (default 4) revisions of the same design, it's retired, and the inventor sees which earlier revisions didn't help.
- **Fairer judges**: the critic gets verified facts (zero water is proven) and claims the simulator disproves are dropped. The novelty judge uses calibrated examples, so it can't give every idea 8–9.
- **Reachable target**: "cooling-related water" (on-site water + power-plant water for cooling energy) must be 10% below the zero-water baseline.

The report includes a **How the agent learned** section: how many revisions beat their parent, the best-score curve, and the notebook lessons.


### Inventor's Workshop (`workshop.py`)

The agent works like an inventor: first on paper and in its mind, then in a lab.

1. **Study** everything: the knowledge base, every past trial in `runs/*/designs.jsonl`, the lab notebook, and earlier lab sessions (`lab_history.json`).
2. **Think on paper.** It writes 6 notebook pages, each using a different thinking method: first principles, a thought experiment (follow one watt of heat on Phoenix's hottest afternoon), a mental prototype (run the machine in your head through a year), inversion, analogy, and learning from the record. Each page has a key insight and napkin math, plus quick checks that need no full simulation.
3. **Choose** the one idea worth lab time.
3b. **Pre-flight check.** Before building, it checks its chosen design against its own lab record (the mistakes earlier first builds really made, measured in the lab) and fixes any it's about to repeat. It never sees this design's test results. The report and `autopilot/progress.md` show the effect: tests passed by the paper design vs. the first build after its own check. Use `--no-preflight` to compare.
4. **Lab.** It builds the idea in a virtual 1 MW pilot data center and runs 10 tests:

| Test | What it checks |
|---|---|
| Commissioning | Coolant at least 2C below the chip limit |
| 600 kW AI rack | Chip cooling can handle next-gen racks |
| Full year, 8 climates | Zero water, PUE at or below today's zero-water design |
| Phoenix record heat wave | 3 days peaking at 50C: no overheating, no extra grid stress |
| Singapore humid heat | Works in hot, humid air |
| Equipment failure | Lose 25% of the main cooling on the hottest days |
| Cooling plant trip | Minutes before chips overheat if cooling stops (need 5+) |
| Winter freeze | No plain water in outdoor coils at -14C |
| 100 MW scale-up | Outdoor land, storage tank size, boreholes |
| Cost and payback | Extra cost paid back by energy savings within 10 years |

For each failed test it writes a **hypothesis**, makes **one change**, and **predicts** the result. Then it re-runs **all** tests. The change is kept only if the prototype got better overall; otherwise it's reverted. A test that resists 3 experiments becomes an open problem.

5. **Report.** `workshop/<time>/lab_report.md` has the notebook pages, the choice, the before/after test table, the experiment log, the final prototype, and open problems.

```
python3 workshop.py --mock      # test without a model
python3 workshop.py             # real session, about 30-60 minutes
python3 workshop.py --pages 8 --experiments 15
```

Lab assumptions (loop volume, footprints, prices, heat wave) are listed at the top of `labtests.py` and in each report.

### 3D lab replay (`replay.py`)

A presentation-ready 3D view of a workshop session, made for people who have never seen the project.

```
python3 replay.py --showcase   # a real overnight session, included in this repo
python3 replay.py --demo
python3 replay.py
python3 replay.py --list
```

(`--demo` uses built-in test data and works before your first session; plain `replay.py` opens your newest real session.)

**Story mode** starts with a short intro screen, then walks through 5 chapters: Learn from the past, Ideas on paper, Pick the best idea, Build and test, Result. Each step has a plain-language caption ("Something breaks: a quarter of the main cooling fails on the hottest days. Can it cope?"), 3-4 key numbers, and PASSED/FAILED or KEPT/UNDONE. "Show all details" opens the full readings and design sheet.

The 3D site looks like a real data center campus: the server building (toggle the roof to see inside), fan coolers, sky panels, cold-water tank, underground wells, backup chiller, office, parking, power substation, generators, fence, road, trees and hills. Only the equipment the AI designed appears. Tests change the world: an orange 50C heat wave, humid Singapore by the sea, snowy Finland, a night-time cooling trip with flashing alarms, and a 100 MW campus view.

**Live weather mode** takes the AI's final design and runs it in today's real weather for Phoenix, Toronto, Dallas, Ashburn, Singapore, Dublin and more (from Open-Meteo, no account needed, refreshed every 10 minutes). The sky, clouds, rain or snow, fan speed, backup chiller and storage tank react, and a panel shows where the heat is going right now, energy overhead, water use, and chip safety margin.

Controls: drag to rotate, scroll to zoom, space to play or pause, arrow keys to step. Press Ctrl+C in Terminal to stop the viewer.

### Getting the most out of qwen2.5:7b on an 8 GB Mac

These upgrades make the same model think and perform better without changing its weights:

| Feature | How to use it | What it does |
|---|---|---|
| Deep thinking | add `--deep` to `inventor.py` or `workshop.py` | Before every design, page, choice or fix, the model first reasons in plain text (bottleneck, rough numbers, options, decision), then answers. About 2x slower, noticeably better ideas. Its thinking is shown in Terminal and in the 3D story. |
| Learning from its best work | automatic | Its best past designs (full specs and scores) and the lab fixes that worked or failed before are added to its prompts. This is in-context learning: it improves without retraining. |
| Combining ideas | automatic in `inventor.py` (`--combine 1`) | Each round, it breeds its two best different designs into a new one. |
| Real weather | `python3 weather.py` (once, needs internet) | Downloads real hourly 2025 weather for all 8 sites from Open-Meteo. Every simulation then uses real weather (including real cloud cover for sky panels). `python3 weather.py --remove` goes back to synthetic. |
| Autopilot | `caffeinate -i python3 autopilot.py --hours 8` | Runs inventor + workshop in a loop all night with deep thinking. After every cycle it updates `autopilot/progress.md` with a table and chart, and says whether the agent is improving (first-build and final test scores, first half vs second half). |
| Training data | `python3 export_training.py` | Every model call is logged. This keeps only the decisions that were measured to be good and saves them as `training/train.jsonl` and `valid.jsonl` (chat format). |

Memory: in deep mode the model uses a 12k context window, about 5.5 GB in total. Close Chrome and other big apps during long runs.

#### Fine-tuning (optional, later)

After a few nights of autopilot you'll have real training examples. Fine-tuning changes the model's weights using them. With 8 GB of RAM:
- A **3B model** (`mlx-community/Qwen2.5-3B-Instruct-4bit`) is realistic with Apple's MLX: `pip3 install mlx-lm`, then `mlx_lm.lora --model mlx-community/Qwen2.5-3B-Instruct-4bit --train --data training --batch-size 1 --iters 300`.
- The **7B model** is at the very edge of 8 GB: it may work with `--batch-size 1 --num-layers 4` and short examples, but it can be very slow and freeze other apps.
- Only fine-tune once you have a few hundred examples, and compare the tuned model against the original on the same autopilot run. That comparison is the result worth reporting.

### Output

Each run creates `runs/<time>/`:
- `report.md` has baselines, the top 3 designs, per-site results, critic flaws, and what's still missing.
- `designs.jsonl` holds every design tested with full results.
- `best.json` has the top 3 designs.

### Files

- `knowledge.json`: technologies, prototypes, water conflicts, why ideas fail, and sources.
- `sites.json`: 8 climates. These are approximate values; replace them with real weather data for serious work.
- `physics.py`: the simulator (heat balance, wet-bulb, chiller efficiency, water use, storage, land limits).
- `inventor.py`: the inventor, critic, and novelty loop.
- `notebook.py`: the lab notebook that turns measured results into lessons.
- `workshop.py`: the inventor's workshop (study, paper, choose, lab, report).
- `autopilot.py`: overnight loop with a progress report.
- `weather.py`: downloads real hourly weather.
- `export_training.py`: builds a fine-tuning dataset from good decisions.
- `labtests.py`: the 10 pilot data center tests.
- `replay.py` + `viewer/`: the 3D replay (three.js r160 is included in `viewer/lib`).

### Honest limits

- The simulator is a **screening model**. It uses standard formulas and rough numbers (synthetic weather, approximate costs, simplified equipment). It catches designs that break physics or fail on hot days, but it can't prove a design works.
- New mechanisms must be mapped onto the simulator's building blocks. Anything outside them is only judged by the critic.
- The critic and novelty judge are LLMs and can be wrong. Check the closest existing ideas in patents and papers yourself.
- A "breakthrough" here is a **hypothesis worth investigating**, not an invention ready to build.

### Ideas to extend it

1. Replace synthetic weather with real hourly data (NOAA or Meteostat) for one site.
2. Add a new building block to `physics.py` (e.g., adsorption chillers or phase-change materials) with real equations.
3. Compare models: does a bigger inventor find better designs?
4. Reuse your Agent Lab idea: check whether the inventor's revisions ever make designs worse.
