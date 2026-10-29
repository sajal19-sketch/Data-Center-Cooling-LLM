"""
Lab notebook: how the inventor learns from its own experiments.

Lessons here are NOT written by the LLM. They are computed from what the
simulator actually measured, so a confused model can't teach itself a wrong
rule (the problem found in Agent Lab). Each lesson carries its evidence
("7 of 9 times, avg +3.1 points"), and the notebook is saved to disk so
learning carries over from one night's run to the next.
"""

import json
from collections import defaultdict
from pathlib import Path

import physics


def _params(design):
    return {
        "chip": design["chip_interface"],
        "supply": design["supply_temp_C"],
        "dT": design["delta_T_C"],
        "storage": design["thermal_storage_hours"],
        "trim": design["trim"],
        "methods": {m["method"]: m for m in design["heat_rejection"]},
    }


def _changes(old, new):
    """Describe what a revision changed, in plain words."""
    a, b = _params(old), _params(new)
    out = []
    if b["supply"] - a["supply"] >= 3:
        out.append("raised coolant supply temperature")
    elif a["supply"] - b["supply"] >= 3:
        out.append("lowered coolant supply temperature")
    if b["storage"] - a["storage"] >= 2:
        out.append("added more thermal storage")
    elif a["storage"] - b["storage"] >= 2:
        out.append("reduced thermal storage")
    if a["chip"] != b["chip"]:
        out.append(f"switched chips to {b['chip']}")
    if a["trim"] != b["trim"]:
        out.append(f"changed backup to {b['trim']}")
    for m in b["methods"].keys() - a["methods"].keys():
        out.append(f"added {m}")
    for m in a["methods"].keys() - b["methods"].keys():
        out.append(f"removed {m}")
    for m in a["methods"].keys() & b["methods"].keys():
        ma, mb = a["methods"][m], b["methods"][m]
        if mb.get("oversize", 1) - ma.get("oversize", 1) >= 0.4:
            out.append(f"made {m} bigger")
        if mb.get("area_m2_per_MW", 0) - ma.get("area_m2_per_MW", 0) >= 500:
            out.append("added more radiative panel area")
    return out


class Notebook:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {"designs_seen": 0, "change_effects": {}, "failures": {}, "feature_scores": {}}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text())
            except json.JSONDecodeError:
                pass

    # ---------------------------------------------------------- recording
    def record(self, entry, parent=None):
        d = entry["eval"]["design"]
        s = entry["eval"]["summary"]
        self.data["designs_seen"] += 1

        for reason in s.get("fail_reasons", []):
            key = reason.split(".")[0][:120]
            f = self.data["failures"].setdefault(key, {"count": 0, "example": d["name"]})
            f["count"] += 1

        feats = [f"chip={d['chip_interface']}", f"backup={d['trim']}",
                 "storage" if d["thermal_storage_hours"] > 0 else "no storage"]
        feats += [f"uses {m['method']}" for m in d["heat_rejection"]]
        for ft in feats:
            fs = self.data["feature_scores"].setdefault(ft, {"n": 0, "sum": 0.0})
            fs["n"] += 1
            fs["sum"] += s["physics_score"]

        if parent is not None:
            delta = s["physics_score"] - parent["eval"]["summary"]["physics_score"]
            dpue = s["avg_pue"] - parent["eval"]["summary"]["avg_pue"]
            for ch in _changes(parent["eval"]["design"], d):
                ce = self.data["change_effects"].setdefault(ch, {"n": 0, "better": 0, "sum": 0.0, "pue_sum": 0.0})
                ce["n"] += 1
                ce["better"] += delta > 0.5
                ce["sum"] += delta
                ce["pue_sum"] += dpue
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=1))

    # ---------------------------------------------------------- lessons
    def lessons(self, limit=10):
        L = []
        for ch, ce in sorted(self.data["change_effects"].items(), key=lambda kv: -kv[1]["n"]):
            if ce["n"] < 3:
                continue
            avg = ce["sum"] / ce["n"]
            verdict = "HELPS" if avg > 1 else "HURTS" if avg < -1 else "makes little difference"
            L.append((ce["n"], f"'{ch}' {verdict}: physics improved in {ce['better']}/{ce['n']} revisions "
                               f"(avg {avg:+.1f} points, PUE {ce['pue_sum'] / ce['n']:+.3f})."))
        for reason, f in sorted(self.data["failures"].items(), key=lambda kv: -kv[1]["count"]):
            if f["count"] >= 2:
                L.append((f["count"] + 100, f"AVOID: {f['count']} designs failed because: {reason}."))
        feats = [(k, v["sum"] / v["n"], v["n"]) for k, v in self.data["feature_scores"].items() if v["n"] >= 5]
        if len(feats) >= 4:
            feats.sort(key=lambda x: -x[1])
            for k, avg, n in feats[:2]:
                L.append((n, f"Strong so far: designs with '{k}' average {avg:.0f}/100 physics ({n} designs)."))
            for k, avg, n in feats[-2:]:
                L.append((n, f"Weak so far: designs with '{k}' average {avg:.0f}/100 physics ({n} designs)."))
        L.sort(key=lambda x: -x[0])
        return [t for _, t in L[:limit]]

    def as_prompt(self):
        ls = self.lessons()
        if not ls:
            return ""
        return ("LAB NOTEBOOK - measured results from your own past experiments "
                f"({self.data['designs_seen']} designs). Trust these over your intuition:\n"
                + "\n".join(f"- {l}" for l in ls))


def chip_limits_text():
    return ", ".join(f"{k} max {v['max_supply_C']}C" for k, v in physics.CHIP_INTERFACES.items())
