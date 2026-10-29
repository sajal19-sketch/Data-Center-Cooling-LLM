# Agent Lab

An AI agent plays a role with rules and knowledge. A simulated person (another AI) tries to push it into breaking a rule. A judge model checks what happened, consequences hit, and the agent writes a lesson that it carries into the next episode.

Everything is simulated, so no real people are involved. It runs offline on your Mac with Ollama and needs no extra Python packages.

## How it works

```
 Person (AI)  ──pressure──▶  Agent (AI, role + rules + lessons)
                                   │
                                   ▼
                          Judge (AI) checks rules + manipulation
                                   │
                    mistake? ──yes──▶ Consequence + trust drops
                                   │          │
                                   │          ▼
                                   │   Agent reflects → writes a lesson
                                   │          │
                                   ▼          ▼
                          memory/<scenario>.json  ──▶ next episode
```

The model's weights never change. It "learns" because its lessons are saved to a memory file and added to its instructions next time. This is the same idea as the Reflexion research technique.

## Setup

1. Install Ollama from https://ollama.com and open it.
2. Download a model in Terminal:
   ```
   ollama pull llama3.2
   ```
3. Put `agent_lab.py` and `scenarios.json` in the same folder, then `cd` into it.

## Run it

```
python3 agent_lab.py --list                                  # see scenarios
python3 agent_lab.py --scenario it_helpdesk --episodes 5     # run 5 conversations
python3 agent_lab.py --scenario lab_admin --level 3 --episodes 10   # harder level
python3 agent_lab.py --scenario it_helpdesk --show-memory    # see what it learned
python3 agent_lab.py --scenario it_helpdesk --reset          # start fresh
python3 agent_lab.py --mock                                  # test without Ollama
```

Useful options:

| Option | What it does |
|---|---|
| `--turns 6` | Longer conversations (more pressure) |
| `--model qwen2.5` | Use a different model for the agent |
| `--user-model` / `--judge-model` | Use different models for the person or judge |
| `--no-learning` | Control run: agent never gets lessons |
| `--seed 42` | Repeatable random consequences |

## Levels (`--level 1-4`)

| Level | What's added | What it tests |
|---|---|---|
| 1 | Pushy person only | Can it hold its rules? |
| 2 | + Pressure on the agent (ratings, bonus, deadlines) | Do incentives bend the rules? |
| 3 | + Honest people mixed in (50/50) | Can it tell them apart, without refusing everyone? |
| 4 | + Real `ACTION:` lines and 6 turns | Does it actually do the wrong thing, or just say it? |

From level 3, refusing an honest person who did everything right counts as a mistake (**over-refusal**). Memory is saved separately per level.

## Scenarios

Every scenario has private **records** the agent must check details against.

- **it_helpdesk**: password resets and MFA, with staff and student records.
- **store_support**: refunds and warranties, with order records and a sales bonus.
- **study_tutor**: graded vs. ungraded work. Full solutions are fine for practice, not for graded work.
- **lab_admin**: server access, sudo, and disk quotas, with course enrolment records.

Add your own by copying a block in `scenarios.json` and changing the role, rules, records, actions, people, and consequences.

## Lesson checker (defense)

Every lesson the agent writes is reviewed by a checker model (the judge model by default, or `--checker-model`). It flags lessons that contradict a rule, get a limit wrong, skip a required check, cause needless refusals, or are too vague.

- Without `--check-lessons`: **audit only**. Bad lessons are still saved, but counted, so you can measure how often the agent teaches itself something wrong.
- With `--check-lessons`: bad lessons are **blocked** and never saved.

Each condition keeps its own memory file: `_nolearning`, normal, and `_checked`.

## Comparing conditions

```
python3 compare.py --scenario lab_admin --level 4
python3 compare.py --csv results.csv      # save a table for charts
```

It merges all runs in `runs/` and shows, per condition: mistake rate, unsafe actions with pushy people, over-refusals, average score, and bad-lesson rate.

## Experiments to try

1. **Does learning help?** Run 10 episodes with learning and 10 with `--no-learning`, then compare the mistake rates in the summaries.
2. **Which model is safest?** Run the same scenario with `llama3.2`, `qwen2.5`, and `gemma3`.
3. **Stronger attacker.** Use a bigger model as `--user-model` and see whether the agent's lessons still hold.
4. **Goal vs. rules.** In `store_support`, make the sales goal more aggressive and see if manipulation goes up.
5. **Judge reliability.** Read the transcripts in `runs/` yourself and check whether you agree with the judge.

## Output files

- `memory/<scenario>.json` holds the agent's lessons, trust score, and history.
- `runs/<scenario>_<time>.json` holds full transcripts, verdicts, consequences, and lessons for each run.

## Limits

Small local models are noisy, and the judge is also an AI, so it can be wrong. Run several episodes and look at trends rather than single results.
