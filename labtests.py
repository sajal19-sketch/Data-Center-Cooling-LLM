"""
Virtual pilot data center: a 1 MW test hall with instruments.

Each test is one step a real engineering team would run before building a
new cooling system. A test returns PASS/FAIL, instrument readings, and a
plain-words reason. Numbers marked 'assumption' are rough engineering
guesses for screening, not measured data.
"""

import copy
import math

import physics

# --- assumptions (rough, for screening) ---
LOOP_LITRES_PER_KW = 2.0          # coolant in pipes, plates and manifolds
IMMERSION_LITRES_PER_KW = 8.0     # extra fluid in immersion tanks
OIL_CP = 2.0                      # kJ/kg.K for immersion oils
ROOM_AIR_BUFFER_S = 60            # air-cooled rooms heat up in about a minute
DRY_COOLER_M2_PER_MW = 120        # footprint per MW per 1.0 oversize (assumption)
TANK_HEIGHT_M = 15
BOREHOLE_DEPTH_M = 150
BOREHOLE_SPACING_M2 = 36          # 6 m x 6 m grid
ELEC_PRICE_PER_MWH = 80           # $ (assumption)
HEAT_PRICE_PER_MWH = 20           # $ paid for reused heat (assumption)
MIN_RIDE_THROUGH_MIN = 5            # minutes to restart cooling (assumption)
MIN_CHIP_MARGIN_C = 2
PILOT_MW = 1
SCALE_MW = 100
OUTDOOR = {"dry_cooler", "adiabatic_dry", "radiative_sky", "evaporative"}
ANTIFREEZE = ("glycol", "oil", "dielectric", "refrigerant", "brine", "fluorocarbon", "hydrocarbon", "antifreeze")
# Fluids with no water in them don't freeze at data center winter temperatures (pour points are about -40C or lower).
# v1 of this test only looked for antifreeze words, so it wrongly failed e.g. "Water-free organic fluid" as if it were water.
NON_AQUEOUS = ("water-free", "waterless", "water free", "non-aqueous", "nonaqueous", "no water", "organic", "synthetic",
               "silicone", "ester", "fluorinated", "pfas", "novec", "galden", "mineral", "hfe", "hfo", "two-phase", "2-phase")
GENERIC = ("", "coolant", "fluid", "liquid", "what fluid")


def freeze_safe(coolant):
    """(safe, reason). Plain water (or an unnamed fluid) in outdoor coils freezes; antifreeze mixes and fluids
    with no water in them don't."""
    c = str(coolant).strip().lower()
    if any(k in c for k in ANTIFREEZE):
        return True, "contains antifreeze"
    if any(k in c for k in NON_AQUEOUS):
        return True, "no water in the fluid"
    if c in GENERIC:
        return False, "fluid not specified, so the lab assumes water"
    if "water" in c:
        return False, "water-based without antifreeze"
    return True, "no water in the fluid"


def _r(passed, readings, why, hint=""):
    return {"passed": bool(passed), "readings": readings, "why": why, "hint": hint}


# ------------------------------------------------------------- the tests

def t_commissioning(d, ctx):
    ci = physics.CHIP_INTERFACES[d["chip_interface"]]
    margin = ci["max_supply_C"] - d["supply_temp_C"]
    rd = {"supply_C": d["supply_temp_C"], "return_C": d["supply_temp_C"] + d["delta_T_C"],
          "chip_limit_C": ci["max_supply_C"], "margin_C": round(margin, 1),
          "input_problems": len(ctx["problems"])}
    if margin < 0:
        return _r(False, rd, f"Coolant at {d['supply_temp_C']}C is above the chip limit {ci['max_supply_C']}C: chips overheat on day one.",
                  "Lower supply_temp_C or use a chip interface that tolerates hotter coolant.")
    if margin < MIN_CHIP_MARGIN_C:
        return _r(False, rd, f"Only {margin:.1f}C safety margin to the chip limit; any sensor error or hot spot overheats chips.",
                  f"Keep supply_temp_C at least {MIN_CHIP_MARGIN_C}C below the limit.")
    if ctx["problems"]:
        return _r(False, rd, "Design sheet has errors: " + "; ".join(ctx["problems"][:2]), "Fix the design values.")
    return _r(True, rd, f"Pilot starts up; coolant {margin:.1f}C below the chip limit.")


def t_rack_density(d, ctx):
    ci = physics.CHIP_INTERFACES[d["chip_interface"]]
    rd = {"rack_kW_supported": ci["rack_kW"], "target_kW": physics.TARGET_RACK_KW, "technology_readiness": ci["trl"]}
    if ci["rack_kW"] < physics.TARGET_RACK_KW:
        return _r(False, rd, f"{d['chip_interface']} handles about {ci['rack_kW']} kW per rack; a 600 kW AI rack overheats.",
                  "Only in_chip_microfluidic (prototype) or two_phase_immersion reach 600 kW in this lab.")
    note = " (prototype technology, TRL %d)" % ci["trl"] if ci["trl"] <= 5 else ""
    return _r(True, rd, f"600 kW test rack stays within limits{note}.")


def t_full_year(d, ctx):
    ev = ctx["eval"]
    s = ev["summary"]
    zw = ctx["base"]["summary"]
    rd = {"PUE": s["avg_pue"], "baseline_PUE": zw["avg_pue"], "onsite_water_L_per_kWh": s["avg_wue_onsite"],
          "cooling_water_L_per_kWh": s["avg_water_cooling"], "baseline_cooling_water": zw["avg_water_cooling"],
          "chiller_hours": {r["site"].split(",")[0].split(" (")[0]: r["chiller_hours"] for r in ev["sites"].values()}}
    if s["sites_failed"]:
        return _r(False, rd, "Overheats over the year at: " + ", ".join(x.split(",")[0] for x in s["sites_failed"]) +
                  ". " + "; ".join(s.get("fail_reasons", [])[:1]), "Add capacity or a backup (trim) for the hours that fail.")
    if s["avg_wue_onsite"] > 0.05:
        return _r(False, rd, f"Uses {s['avg_wue_onsite']} L/kWh fresh water on site; target is zero.",
                  "Replace evaporative parts with dry ones, or limit spraying to very few hours.")
    if s["avg_pue"] > zw["avg_pue"]:
        return _r(False, rd, f"PUE {s['avg_pue']} is worse than today's zero-water design ({zw['avg_pue']}).",
                  "Cut chiller hours: warmer coolant, bigger passive capacity, or storage for hot afternoons.")
    return _r(True, rd, f"Zero water and PUE {s['avg_pue']} at or below the zero-water baseline {zw['avg_pue']} across all climates.")


def _heatwave(weather, record_C=50.0, days=3):
    """Warm the hottest 3 days so the peak reaches Phoenix's all-time record (about 50C)."""
    w = [dict(h) for h in weather]
    daily = [sum(h["t"] for h in w[i * 24:(i + 1) * 24]) / 24 for i in range(365)]
    hot = max(range(365 - days), key=lambda i: sum(daily[i:i + days]))
    window = w[hot * 24:(hot + days) * 24]
    extra = max(record_C - max(h["t"] for h in window), 0)
    for h in window:
        h["t"] += extra
        h["twb"] = physics.wet_bulb(h["t"], h["rh"])
    return w, max(h["t"] for h in window)


def t_heat_wave(d, ctx):
    site = ctx["sites"]["phoenix"]
    w, peak = _heatwave(ctx["weathers"]["phoenix"])
    r = physics.simulate(d, site, w)
    b = physics.simulate(ctx["base"]["design"], site, w)
    normal = ctx["eval"]["sites"]["phoenix"]
    rd = {"peak_air_C": round(peak, 1), "overheat_hours": r["overheat_hours"],
          "peak_cooling_power_per_MW_IT": r["peak_overhead"], "baseline_peak": b["peak_overhead"],
          "extra_chiller_hours": r["chiller_hours"] - normal["chiller_hours"]}
    if r["overheat_hours"] or r["fails"]:
        return _r(False, rd, f"During a 3-day heat wave peaking at {peak:.0f}C the servers overheat for {r['overheat_hours']} hours.",
                  "Add backup cooling (trim chiller) or enough storage to cover the hottest afternoons.")
    if r["peak_overhead"] > b["peak_overhead"] + 0.005:
        return _r(False, rd, f"Peak cooling power {r['peak_overhead']} MW per MW IT is higher than today's design "
                             f"({b['peak_overhead']}): it would stress the grid exactly when it's weakest.",
                  "Shift heat rejection away from the hottest hours (storage) or raise coolant temperature.")
    return _r(True, rd, f"Rides out a {peak:.0f}C heat wave with peak cooling power {r['peak_overhead']} (baseline {b['peak_overhead']}).")


def t_humid(d, ctx):
    r = ctx["eval"]["sites"]["singapore"]
    b = ctx["base"]["sites"]["singapore"]
    rd = {"PUE_singapore": r["pue"], "baseline_PUE_singapore": b["pue"], "water_L_per_kWh": r["wue_onsite_L_per_kWh"],
          "chiller_hours": r["chiller_hours"], "overheat_hours": r["overheat_hours"]}
    if r["fails"]:
        return _r(False, rd, "Overheats in Singapore's hot, humid climate.", "Humid air ruins evaporative and radiative cooling; add dry capacity or a chiller.")
    if r["pue"] > b["pue"] + 0.01:
        return _r(False, rd, f"In Singapore PUE is {r['pue']} vs {b['pue']} for today's zero-water design.",
                  "Radiative panels and spraying work poorly in humid air; rely on warmer coolant or the sea (water_body).")
    return _r(True, rd, f"Works in Singapore at PUE {r['pue']} (baseline {b['pue']}).")


def t_equipment_failure(d, ctx):
    dd = copy.deepcopy(d)
    real = [m for m in dd["heat_rejection"] if m["method"] != "heat_reuse"] or dd["heat_rejection"]
    m = real[0]                      # main piece of cooling equipment
    lost = m["method"]
    if "oversize" in m:
        m["oversize"] *= 0.75
    elif "area_m2_per_MW" in m:
        m["area_m2_per_MW"] *= 0.75
    elif "borehole_m_per_MW" in m:
        m["borehole_m_per_MW"] *= 0.75
    else:                            # one-piece systems (e.g. sea water intake): lose a quarter by
        m["method"] = "dry_cooler"   # treating the rest as a small dry cooler backup
        m["oversize"] = 0.25
    site = ctx["sites"]["phoenix"]
    r = physics.simulate(dd, site, ctx["weathers"]["phoenix"])
    normal = ctx["eval"]["sites"]["phoenix"]
    rd = {"failed_part": f"25% of {lost}", "overheat_hours": r["overheat_hours"],
          "peak_power_normal": normal["peak_overhead"], "peak_power_with_failure": r["peak_overhead"]}
    if r["overheat_hours"] or r["fails"]:
        return _r(False, rd, f"Losing a quarter of the {lost} capacity in Phoenix overheats the servers for {r['overheat_hours']} hours.",
                  "Real sites need N+1 redundancy: oversize the main method or keep a backup (trim chiller).")
    return _r(True, rd, f"Survives losing 25% of {lost}; peak power rises from {normal['peak_overhead']} to {r['peak_overhead']}.")


def ride_through_minutes(d):
    ci = physics.CHIP_INTERFACES[d["chip_interface"]]
    if d["chip_interface"] == "air":
        loop_kj = ROOM_AIR_BUFFER_S * PILOT_MW * 1000
    else:
        rise = max(ci["max_supply_C"] - d["supply_temp_C"], 0)
        loop_kj = LOOP_LITRES_PER_KW * 1000 * physics.CP_WATER * rise
        if "immersion" in d["chip_interface"]:
            loop_kj += IMMERSION_LITRES_PER_KW * 1000 * 0.85 * OIL_CP * rise
    storage_kj = d["thermal_storage_hours"] * PILOT_MW * 3.6e6
    return (loop_kj + storage_kj) / (PILOT_MW * 1000) / 60


def t_outage(d, ctx):
    mins = ride_through_minutes(d)
    rd = {"ride_through_minutes": round(mins, 1), "required_minutes": MIN_RIDE_THROUGH_MIN,
          "storage_hours": d["thermal_storage_hours"]}
    if mins < MIN_RIDE_THROUGH_MIN:
        return _r(False, rd, f"If the cooling plant trips (power blip, controller crash), chips hit their limit in "
                             f"{mins:.1f} minutes; restarting takes about {MIN_RIDE_THROUGH_MIN}.",
                  "Add thermal storage (even 0.5 h) or keep coolant further below the chip limit.")
    return _r(True, rd, f"Coolant and storage keep chips safe for {mins:.0f} minutes after a cooling plant trip.")


def t_freeze(d, ctx):
    w = ctx["weathers"].get("hamina") or min(ctx["weathers"].values(), key=lambda w: min(h["t"] for h in w))
    tmin = min(h["t"] for h in w)
    outdoor = [m["method"] for m in d["heat_rejection"] if m["method"] in OUTDOOR]
    safe, reason = freeze_safe(d["coolant"])
    rd = {"coldest_air_C": round(tmin, 1), "outdoor_equipment": outdoor, "coolant": d["coolant"], "fluid_check": reason}
    if outdoor and tmin < 0 and not safe:
        return _r(False, rd, f"Coolant '{d['coolant']}' runs through outdoor {', '.join(outdoor)}; at {tmin:.0f}C it freezes and bursts the coils.",
                  "Use water-glycol or a fluid with no water in outdoor loops (or an intermediate heat exchanger).")
    return _r(True, rd, "No freezing risk at the coldest site." if outdoor else "No outdoor wet equipment to freeze.")


def land_per_mw(d):
    m2 = 0.0
    parts = {}
    for m in d["heat_rejection"]:
        n = m["method"]
        if n in ("dry_cooler", "adiabatic_dry"):
            a = DRY_COOLER_M2_PER_MW * m.get("oversize", 1.0)
        elif n == "radiative_sky":
            a = m.get("area_m2_per_MW", 0)
        elif n == "ground_loop":
            a = m.get("borehole_m_per_MW", 0) / BOREHOLE_DEPTH_M * BOREHOLE_SPACING_M2
        elif n == "evaporative":
            a = 40
        else:
            a = 20
        parts[n] = round(a)
        m2 += a
    tank_m3 = d["thermal_storage_hours"] * 3.6e9 / (physics.CP_WATER * 1000 * 1000 * max(d["delta_T_C"], 1))
    tank_m2 = tank_m3 / TANK_HEIGHT_M
    parts["storage_tank"] = round(tank_m2)
    return m2 + tank_m2, parts, tank_m3


def t_scale_up(d, ctx):
    need, parts, tank_m3 = land_per_mw(d)
    fits = {sid: need <= s["land_m2_per_MW"] for sid, s in ctx["sites"].items()}
    boreholes = sum(m.get("borehole_m_per_MW", 0) for m in d["heat_rejection"] if m["method"] == "ground_loop") \
        * SCALE_MW / BOREHOLE_DEPTH_M
    rd = {"outdoor_land_m2_per_MW": round(need), "breakdown_m2_per_MW": parts,
          "land_100MW_hectares": round(need * SCALE_MW / 10000, 1),
          "storage_tank_100MW_m3": round(tank_m3 * SCALE_MW), "boreholes_100MW": round(boreholes),
          "fits_at": [s for s, ok in fits.items() if ok]}
    key = [s for s in ("ashburn", "phoenix") if s in fits]
    bad = [s for s in key if not fits[s]]
    if bad:
        return _r(False, rd, f"A 100 MW campus needs about {need * SCALE_MW / 10000:.0f} hectares of outdoor equipment; "
                             f"that doesn't fit the land typically available in {', '.join(bad)}.",
                  "Shrink the biggest item in the breakdown: panel area, borehole field, or storage tank.")
    return _r(True, rd, f"100 MW fits: about {need * SCALE_MW / 10000:.1f} hectares of outdoor equipment.")


def t_economics(d, ctx):
    s = ctx["eval"]["summary"]
    zw = ctx["base"]["summary"]
    extra = s["avg_capex_per_MW"] - zw["avg_capex_per_MW"]
    reused = sum(r["heat_reused_pct"] for r in ctx["eval"]["sites"].values()) / len(ctx["eval"]["sites"]) / 100
    heat_income = reused * 8760 * HEAT_PRICE_PER_MWH
    saving = (zw["avg_pue"] - s["avg_pue"]) * 8760 * ELEC_PRICE_PER_MWH + heat_income
    payback = extra / saving if saving > 0 else float("inf")
    rd = {"capex_per_MW": s["avg_capex_per_MW"], "baseline_capex_per_MW": zw["avg_capex_per_MW"],
          "energy_saving_per_MW_year": round(saving - heat_income), "heat_sales_per_MW_year": round(heat_income), "payback_years": None if math.isinf(payback) else round(payback, 1)}
    if extra <= 0 and saving >= 0:
        return _r(True, rd, "Cheaper to build and no more expensive to run than today's design.")
    if payback <= 10:
        return _r(True, rd, f"Costs ${extra:,.0f}/MW more but pays back in {payback:.1f} years from energy savings.")
    return _r(False, rd, f"Costs ${extra:,.0f}/MW more and saves ${max(saving, 0):,.0f}/MW/year: "
                         + ("never pays back." if math.isinf(payback) else f"payback {payback:.0f} years."),
              "Cut the most expensive part or improve PUE further.")


TESTS = [
    ("commissioning", "Commissioning at the design point", t_commissioning),
    ("rack_density", "600 kW AI rack test", t_rack_density),
    ("full_year", "Full year in 8 climates", t_full_year),
    ("heat_wave", "Phoenix record heat wave (50C, 3 days)", t_heat_wave),
    ("humid", "Singapore humid heat", t_humid),
    ("equipment_failure", "Equipment failure (lose 25% of main cooling)", t_equipment_failure),
    ("outage", "Cooling plant trip (ride-through)", t_outage),
    ("freeze", "Winter freeze (coldest site)", t_freeze),
    ("scale_up", "Scale-up to a 100 MW campus", t_scale_up),
    ("economics", "Cost and payback", t_economics),
]


def run_all(raw, sites, weathers, base_eval):
    """Run every lab test. Returns (results list, ctx)."""
    d, problems = physics.clean_design(raw)
    ev = physics.evaluate(raw, sites, weathers)
    ctx = {"problems": problems, "eval": ev, "sites": sites, "weathers": weathers,
           "base": {"design": physics.clean_design(physics.BASELINES["zero_water_closed_loop"])[0],
                    "summary": base_eval["summary"], "sites": base_eval["sites"]}}
    out = []
    for tid, name, fn in TESTS:
        needs = {"heat_wave": "phoenix", "equipment_failure": "phoenix", "humid": "singapore"}
        if tid in needs and needs[tid] not in sites:
            continue
        res = fn(d, ctx)
        res.update({"id": tid, "name": name})
        out.append(res)
    return out, ctx


def napkin(raw, sites, weathers):
    """'Paper' checks an inventor can do in their head: no full-year simulation."""
    d, problems = physics.clean_design(raw)
    ctx = {"problems": problems}
    checks = [("commissioning", t_commissioning(d, ctx)), ("rack_density", t_rack_density(d, {})),
              ("outage", t_outage(d, {})), ("freeze", t_freeze(d, {"weathers": weathers}))]
    sl = {"sites": sites}
    checks.append(("scale_up", t_scale_up(d, sl)))
    hot = {}
    for sid in ("phoenix", "singapore"):
        if sid in weathers:
            w = weathers[sid]
            key = "t" if sid == "phoenix" else "twb"
            day = max(range(365), key=lambda i: sum(h[key] for h in w[i * 24:(i + 1) * 24]))
            r = physics.simulate(d, sites[sid], w[day * 24:(day + 1) * 24])
            covered = 24 - r["chiller_hours"] - r["evap_trim_hours"] - r["overheat_hours"]
            hot[sid] = {"passive_hours_of_24": covered, "overheat_hours": r["overheat_hours"]}
    return {"checks": {k: {"passed": v["passed"], "why": v["why"]} for k, v in checks},
            "hottest_day": hot,
            "passed": sum(v["passed"] for _, v in checks), "total": len(checks)}
