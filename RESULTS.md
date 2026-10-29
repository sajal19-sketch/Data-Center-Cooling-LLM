# Results: 3 overnight runs

Setup: MacBook Air (8 GB RAM), `qwen2.5:7b` through Ollama, deep thinking on, `autopilot.py --hours 8`.
Each cycle = the inventor tests 12 designs in simulation, then the Inventor's Workshop picks one idea, builds it and runs up to about 7 lab experiments. "First build" is the score before any experiment; "final" is after.

## Night 1 (9 cycles)

| Cycle | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | Avg |
|---|---|---|---|---|---|---|---|---|---|---|
| First build | 7 | 7 | 8 | 7 | 4 | 8 | 7 | 8 | 6 | 6.9 |
| Final | 9 | 9 | 9 | 9 | 8 | 9 | 9 | 9 | 9 | 8.9 |

## Night 2 (9 cycles)

| Cycle | Prototype | Best design score | First build | Final | Fixes kept |
|---|---|---|---|---|---|
| 1 | SkyCoolMicro | 71.8 | 8 | 9 | 1/5 |
| 2 | PhoenixThermix2 | 76.4 | 7 | 9 | 5/6 |
| 3 | SeaCool | 74.6 | 6 | 9 | 5/6 |
| 4 | SkyChillHybrid | 77.4 | 8 | 9 | 4/4 |
| 5 | SkyGroundMicroHybrid | 73.4 | 7 | 9 | 5/5 |
| 6 | PhoenixMicroCool | 73.8 | 6 | 9 | 6/7 |
| 7 | HybridChipGroundLoop | 74.2 | 8 | 9 | 4/4 |
| 8 | MicroCool PhoenixPlus | 78.2 | 7 | 9 | 5/5 |
| 9 | PhoenixBoostHybrid | 73.4 | 8 | 9 | 3/4 |
| | **Average** | | **7.2** | **9.0** | |

## Night 3 (9 cycles, 8 completed) with the new pre-flight check

Before building, the AI checks its chosen design against its own lab record (the mistakes earlier first builds made). It never sees this design's test results.

| Cycle | Prototype | On paper | First build | First build (freeze bug fixed) | Final |
|---|---|---|---|---|---|
| 10 | PhoenixHybridMaxPro | 7 | 8 | 9 | 9 |
| 11 | TermiteNet | 8 | 8 | 9 | 9 |
| 12 | (stopped: model error in pre-flight, now handled) | - | - | - | - |
| 13 | HybridCool Phoenix600 | 7 | 8 | 9 | 9 |
| 14 | SkyCool Phoenix Pro | 7 | 7 | 8 | 9 |
| 15 | HybridCool PhoenixMax | 8 | 8 | 9 | 9 |
| 16 | HybridCool PhoenixMax2 | 7 | 7 | 8 | 9 |
| 17 | SkyHybridPhoenixMax600 | 7 | 8 | 9 | 9 |
| 18 | SkyDryPhoenixMax | 7 | 7 | 8 | 9 |
| | **Average** | **7.2** | **7.6** | **8.6** | **9.0** |

The pre-flight check raised the score in 3 of 8 cycles (paper 7.2 -> first build 7.6).

## The freeze-test bug

On night 3, all 8 first builds failed the winter-freeze test with the same coolant: "Water-free organic fluid". A fluid with no water doesn't freeze at -12C. The test (v1) only accepted names containing words like "glycol" or "dielectric", so it treated the fluid as water. The AI's pre-flight check had answered "Winter freeze: already OK", and it was right.

The AI also trusted the test: in its experiments it "fixed" the problem by switching to water-glycol, and the buggy test rewarded it. A good reminder that an agent optimizes for whatever the test measures.

Fix: `labtests.py` (v2) treats fluids with no water as freeze-safe, and still fails plain water or an unnamed fluid. `python3 rescore.py` re-checks every saved session (only the freeze test changed, so nothing else is re-run). Nights 1 and 2 are shown above as measured with the v1 test.

## The open problem: cost

No final prototype passed "Cost and payback" (extra cost paid back by energy savings within 10 years). A brute-force sweep of 576 designs reached the same ceiling of 9/10:

- Cold plates pay back (about 7 years) but can't cool 600 kW racks.
- In-chip microfluidic cooling handles 600 kW but costs far more than it saves.

An affordable, 600 kW-capable, zero-water design is the real open problem.

## What this shows (and doesn't)

- A 7B model on a laptop can run a structured invent-test-fix loop for hours without supervision.
- In-context learning (lab record, notebook, past fixes) is enough to improve first designs a little across nights; fine-tuning is the next experiment (`export_training.py`).
- The simulator is a screening model; none of this proves a real design works.
