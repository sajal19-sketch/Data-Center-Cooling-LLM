"""
Cooling Lab physics simulator.

Runs a cooling design through a full simulated year (8,760 hours) at a site,
using simple, standard engineering relationships. It's a screening tool to
catch designs that break physics or fail on hot days. It is NOT a substitute
for real CFD, lab tests, or a pilot plant.

Units: everything is per 1 MW of IT load. Heat in MW, water in litres,
temperatures in C.
"""

import json
import math
import random
from pathlib import Path

LATENT_HEAT_KJ_PER_KG = 2430.0     # water evaporating at ~30 C
CP_AIR = 1.005                     # kJ/kg.K
CP_WATER = 4.186                   # kJ/kg.K
COOLING_TOWER_CYCLES = 4           # cycles of concentration -> blowdown
OTHER_OVERHEAD = 0.05              # UPS losses, lighting, etc. (fraction of IT)
HOURS = 8760

# What each way of cooling the chips allows. max_supply_C = warmest coolant
# the chips can take. Numbers for in-chip are speculative (prototype stage).
CHIP_INTERFACES = {
    "air": {"max_supply_C": 27, "rack_kW": 40, "pump_fan": 0.08, "capex": 300_000, "trl": 9},
    "cold_plate": {"max_supply_C": 45, "rack_kW": 250, "pump_fan": 0.025, "capex": 650_000, "trl": 9},
    "single_phase_immersion": {"max_supply_C": 45, "rack_kW": 200, "pump_fan": 0.02, "capex": 1_000_000, "trl": 8},
    "two_phase_immersion": {"max_supply_C": 50, "rack_kW": 600, "pump_fan": 0.015, "capex": 1_300_000, "trl": 7},
    "in_chip_microfluidic": {"max_supply_C": 60, "rack_kW": 1000, "pump_fan": 0.03, "capex": 900_000, "trl": 4},
}

METHODS = ["dry_cooler", "adiabatic_dry", "evaporative", "radiative_sky",
           "ground_loop", "water_body", "heat_reuse"]

# Rough capital costs per MW of IT. Guesses for comparison only.
CAPEX = {
    "dry_cooler": 120_000, "adiabatic_dry": 150_000, "evaporative": 80_000,
    "radiative_sky_per_m2": 150, "ground_loop_per_m": 70, "water_body": 400_000,
    "heat_reuse": 350_000, "storage_per_MWh": 40_000, "chiller": 250_000,
}

TARGET_RACK_KW = 600   # Nvidia Kyber-class racks, expected 2H 2027


# ---------------------------------------------------------------- weather

def wet_bulb(t, rh):
    """Stull (2011) wet-bulb approximation. t in C, rh in %."""
    rh = min(max(rh, 5), 99)
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
            + math.atan(t + rh) - math.atan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh) - 4.686035)


WEATHER_DIR = Path(__file__).resolve().parent / "weather"


def real_weather(sid, site):
    """Real hourly weather downloaded by weather.py (Open-Meteo archive), if present."""
    f = WEATHER_DIR / f"{sid}.json" if sid else None
    if not f or not f.exists():
        return None
    try:
        data = json.loads(f.read_text())
    except (json.JSONDecodeError, OSError):
        return None
    t, rh, cloud, day = data["temperature_2m"], data["relative_humidity_2m"], data.get("cloud_cover"), data.get("is_day")
    hours = []
    wb = site.get("water_body")
    for i in range(HOURS):
        k = i % len(t)
        ti = t[k] if t[k] is not None else (hours[-1]["t"] if hours else site["temp_mean"])
        ri = rh[k] if rh[k] is not None else (hours[-1]["rh"] if hours else site["rh_mean"])
        ri = min(max(ri, 5), 99)
        d = i // 24
        water_t = (wb["temp_mean"] + wb["seasonal_amp"] *
                   math.cos(2 * math.pi * (d - site["peak_day"] - 30) / 365)) if wb else None
        hr = {"t": ti, "rh": ri, "twb": wet_bulb(ti, ri),
              "night": (not day[k]) if day and day[k] is not None else (i % 24 < 6 or i % 24 >= 20),
              "water_t": water_t}
        if cloud and cloud[k] is not None:
            hr["cloud"] = cloud[k]
        hours.append(hr)
    return hours


def weather_source(sids):
    real = [s for s in sids if (WEATHER_DIR / f"{s}.json").exists()]
    if not real:
        return "synthetic (run  python3 weather.py  to download real hourly weather)"
    if len(real) == len(sids):
        return "real hourly weather for all sites (Open-Meteo)"
    return f"real for {', '.join(real)}; synthetic for the rest"


def make_weather(site, seed=0, sid=None):
    """Hourly year for a site: real downloaded weather if available, otherwise synthetic."""
    real = real_weather(sid, site)
    if real:
        return real
    rng = random.Random(seed + sum(map(ord, site["name"])))
    hours, swing = [], 0.0
    for d in range(365):
        swing = 0.8 * swing + rng.gauss(0, 1.6)          # multi-day warm/cold spells
        season = math.cos(2 * math.pi * (d - site["peak_day"]) / 365)
        wb = site.get("water_body")
        water_t = (wb["temp_mean"] + wb["seasonal_amp"] *
                   math.cos(2 * math.pi * (d - site["peak_day"] - 30) / 365)) if wb else None
        for h in range(24):
            daily = math.cos(2 * math.pi * (h - 15) / 24)
            t = site["temp_mean"] + site["seasonal_amp"] * season + site["daily_amp"] * daily + swing
            rh = site["rh_mean"] + site["rh_summer_change"] * season - 12 * daily
            rh = min(max(rh, 5), 98)
            night = h < 6 or h >= 20
            hours.append({"t": t, "rh": rh, "twb": wet_bulb(t, rh), "night": night,
                          "water_t": water_t})
    return hours


# ---------------------------------------------------------------- helpers

def fraction_coolable(t_sink, approach, ts, tr):
    """Share of the load a heat sink at t_sink can take, cooling coolant from tr down to ts."""
    if t_sink + approach <= ts:
        return 1.0
    if t_sink + approach >= tr:
        return 0.0
    return (tr - (t_sink + approach)) / (tr - ts)


def chiller_cop(ts, t_air):
    t_evap = ts - 3 + 273.15
    t_cond = t_air + 12 + 273.15
    if t_cond <= t_evap:
        return 10.0
    return min(max(0.5 * t_evap / (t_cond - t_evap), 2.0), 10.0)


# ---------------------------------------------------------------- validation

def clean_design(raw):
    """Turn an LLM's design into safe, typed values. Returns (design, problems)."""
    problems = []
    d = {}
    d["name"] = str(raw.get("name", "Unnamed design"))[:80]
    d["one_line"] = str(raw.get("one_line", ""))[:300]
    d["how_it_works"] = [str(x)[:300] for x in (raw.get("how_it_works") or [])][:8]
    d["what_is_new"] = str(raw.get("what_is_new", ""))[:500]

    ci = str(raw.get("chip_interface", "cold_plate")).strip().lower()
    if ci not in CHIP_INTERFACES:
        problems.append(f"Unknown chip_interface '{ci}', treated as cold_plate.")
        ci = "cold_plate"
    d["chip_interface"] = ci
    d["coolant"] = str(raw.get("coolant", "water-glycol"))[:80]
    d["fluorinated_fluid"] = bool(raw.get("fluorinated_fluid", False))

    def num(key, default, lo, hi):
        try:
            v = float(raw.get(key, default))
        except (TypeError, ValueError):
            problems.append(f"{key} was not a number, used {default}.")
            v = default
        if not lo <= v <= hi:
            problems.append(f"{key}={v} outside {lo}-{hi}, clamped.")
            v = min(max(v, lo), hi)
        return v

    d["supply_temp_C"] = num("supply_temp_C", 35, 5, 90)
    d["delta_T_C"] = num("delta_T_C", 10, 1, 40)
    d["thermal_storage_hours"] = num("thermal_storage_hours", 0, 0, 48)
    trim = str(raw.get("trim", "chiller")).strip().lower()
    if trim not in ("chiller", "evaporative", "none"):
        problems.append(f"Unknown trim '{trim}', treated as chiller.")
        trim = "chiller"
    d["trim"] = trim

    methods = []
    for m in raw.get("heat_rejection") or []:
        if isinstance(m, str):
            m = {"method": m}
        if not isinstance(m, dict):
            continue
        name = str(m.get("method", "")).strip().lower()
        if name not in METHODS:
            problems.append(f"Unknown heat_rejection method '{name}' ignored. "
                            f"Map new ideas onto: {', '.join(METHODS)}.")
            continue
        entry = {"method": name}
        try:
            if name in ("dry_cooler", "adiabatic_dry"):
                entry["oversize"] = min(max(float(m.get("oversize", 1.0)), 0.5), 4.0)
            if name == "radiative_sky":
                entry["area_m2_per_MW"] = min(max(float(m.get("area_m2_per_MW", 2000)), 0), 50_000)
            if name == "ground_loop":
                entry["borehole_m_per_MW"] = min(max(float(m.get("borehole_m_per_MW", 5000)), 0), 100_000)
        except (TypeError, ValueError):
            problems.append(f"Bad numbers for {name}; defaults used.")
        methods.append(entry)
    if not methods:
        problems.append("No valid heat_rejection methods; added dry_cooler.")
        methods = [{"method": "dry_cooler", "oversize": 1.0}]
    d["heat_rejection"] = methods

    for k in ("claimed_wue", "claimed_pue"):
        try:
            d[k] = float(raw.get(k)) if raw.get(k) is not None else None
        except (TypeError, ValueError):
            d[k] = None
    return d, problems


# ---------------------------------------------------------------- simulation

def simulate(design, site, weather):
    """Simulate one design at one site for a year. Returns metrics and flags."""
    ci = CHIP_INTERFACES[design["chip_interface"]]
    ts = design["supply_temp_C"]
    tr = ts + design["delta_T_C"]
    flags, fails = [], []

    if ts > ci["max_supply_C"]:
        fails.append(f"Coolant {ts:.0f}C is hotter than {design['chip_interface']} chips can take "
                     f"(max {ci['max_supply_C']}C). Chips would overheat.")
    if design["chip_interface"] == "air" and design["delta_T_C"] > 20:
        flags.append("Very large air temperature rise; hot spots likely.")
    if design["fluorinated_fluid"]:
        flags.append("Fluorinated (PFAS) fluid: regulatory and supply risk (3M exited PFAS in 2025).")
    if ci["trl"] <= 5:
        flags.append(f"{design['chip_interface']} is prototype-stage (TRL {ci['trl']}); numbers are speculative.")

    land = site["land_m2_per_MW"]
    methods = []
    for m in design["heat_rejection"]:
        m = dict(m)
        if m["method"] == "water_body" and not site.get("water_body"):
            flags.append("No sea/lake at this site; water_body method unavailable here.")
            continue
        if m["method"] == "radiative_sky" and m["area_m2_per_MW"] > land:
            flags.append(f"Radiative panels need {m['area_m2_per_MW']:.0f} m2/MW but only "
                         f"{land} m2/MW of land here; capped.")
            m["area_m2_per_MW"] = land
        methods.append(m)

    storage_cap = design["thermal_storage_hours"]          # MWh per MW
    soc = storage_cap
    water_L = withdrawal_L = elec_over = 0.0
    passive_hours = overheat_hours = chiller_hours = evap_trim_hours = 0
    peak_over = 0.0
    reused = 0.0
    ground_used = 0.0
    ground_cap_total = 0.0
    load = 1.0 + ci["pump_fan"]                             # heat to reject

    for hr in weather:
        t, twb = hr["t"], hr["twb"]
        remaining = load
        over = ci["pump_fan"] + OTHER_OVERHEAD
        spare = 0.0
        for m in methods:
            name = m["method"]
            cap = 0.0
            if name == "dry_cooler":
                approach = max(6.0 / m["oversize"], 1.5)
                cap = fraction_coolable(t, approach, ts, tr) * load
                fan_rate = 0.015 / m["oversize"] ** 1.5   # bigger coil -> slower fans (cube law)
            elif name == "adiabatic_dry":
                approach = max(6.0 / m["oversize"], 1.5)
                cap = fraction_coolable(t, approach, ts, tr) * load
                fan_rate = 0.015 / m["oversize"] ** 1.5   # bigger coil -> slower fans (cube law)
                if cap < remaining:                           # spray to pre-cool air
                    t_eff = t - 0.8 * (t - twb)
                    cap_wet = fraction_coolable(t_eff, approach, ts, tr) * load
                    extra = min(cap_wet, remaining) - min(cap, remaining)
                    if extra > 0:
                        air_kg_per_kWh = 3600 / (CP_AIR * 10)
                        water_L += extra * 1000 * air_kg_per_kWh * CP_AIR * (t - t_eff) / LATENT_HEAT_KJ_PER_KG
                        cap = cap_wet
            elif name == "evaporative":
                cap = fraction_coolable(twb, 4.0, ts, tr) * load
                fan_rate = 0.01
            elif name == "radiative_sky":
                hum = min(max(1 - 0.5 * (hr["rh"] - 30) / 70, 0.4), 1.0)
                clarity = (1 - hr["cloud"] / 130) if "cloud" in hr else site["sky_clarity"]
                base = (70 if hr["night"] else 35) * clarity * hum
                w_m2 = min(base + 5 * max((ts + tr) / 2 - t, 0), 250)
                cap = m["area_m2_per_MW"] * w_m2 / 1e6
                if (ts + tr) / 2 < t - 3:
                    cap *= 0.3                               # fluid colder than air: weak
                fan_rate = 0.005
            elif name == "ground_loop":
                tg = site["temp_mean"] + 1
                cap = fraction_coolable(tg, 4.0, ts, tr) * m["borehole_m_per_MW"] * 40 / 1e6
                ground_cap_total += m["borehole_m_per_MW"] * 40 / 1e6
                fan_rate = 0.01
            elif name == "water_body":
                cap = fraction_coolable(hr["water_t"], 3.0, ts, tr) * load
                fan_rate = 0.01
            elif name == "heat_reuse":
                demand = site["district_heat_demand"] * (0.1 + min(max((16 - t) / 16, 0), 1))
                cap = min(demand, 1.0)
                fan_rate = 0.0
            used = min(cap, remaining)
            remaining -= used
            over += used * fan_rate
            spare += max(cap - used, 0) if name != "heat_reuse" else 0
            if name == "water_body":
                withdrawal_L += used * 1000 * 3600 / (CP_WATER * 5)
            if name == "evaporative":
                water_L += used * 1000 * 3600 / LATENT_HEAT_KJ_PER_KG * (1 + 1 / (COOLING_TOWER_CYCLES - 1))
            if name == "heat_reuse":
                reused += used
            if name == "ground_loop":
                ground_used += used

        # thermal storage: charge with spare passive capacity, discharge on deficit
        if storage_cap > 0:
            if remaining > 0 and soc > 0:
                d = min(remaining, soc, 1.0)
                soc -= d
                remaining -= d
            elif remaining <= 0 and soc < storage_cap:
                soc += min(spare, storage_cap - soc, 0.5) * 0.9

        if remaining > 1e-6:
            if design["trim"] == "chiller":
                e = remaining / chiller_cop(ts, t)
                over += e
                chiller_hours += 1
            elif design["trim"] == "evaporative":
                water_L += remaining * 1000 * 3600 / LATENT_HEAT_KJ_PER_KG * (1 + 1 / (COOLING_TOWER_CYCLES - 1))
                over += remaining * 0.01
                evap_trim_hours += 1
            else:
                overheat_hours += 1
        else:
            passive_hours += 1
        elec_over += over
        peak_over = max(peak_over, over)

    if overheat_hours > 9:
        fails.append(f"Not enough cooling for {overheat_hours} hours/year and no backup (trim='none'). "
                     f"Servers would overheat.")
    if ground_cap_total and ground_used / ground_cap_total > 0.7:
        flags.append("Ground loop used near full capacity all year: ground will slowly heat up "
                     "and lose capacity over years unless heat is balanced seasonally.")
    if withdrawal_L:
        flags.append("Sea water: no fresh water used, but needs marine discharge permits "
                     "and warm-water impact studies.")

    pue = 1 + elec_over / HOURS
    wue = water_L / (HOURS * 1000)
    indirect = pue * site["grid_water_L_per_kWh"]
    capex = ci["capex"]
    for m in methods:
        n = m["method"]
        if n in ("dry_cooler", "adiabatic_dry"):
            capex += CAPEX[n] * m["oversize"]
        elif n == "radiative_sky":
            capex += CAPEX["radiative_sky_per_m2"] * m["area_m2_per_MW"]
        elif n == "ground_loop":
            capex += CAPEX["ground_loop_per_m"] * m["borehole_m_per_MW"]
        else:
            capex += CAPEX[n]
    capex += CAPEX["storage_per_MWh"] * storage_cap
    if design["trim"] == "chiller":
        capex += CAPEX["chiller"]
    elif design["trim"] == "evaporative":
        capex += CAPEX["evaporative"]

    return {
        "site": site["name"],
        "pue": round(pue, 3),
        "wue_onsite_L_per_kWh": round(wue, 3),
        "water_indirect_L_per_kWh": round(indirect, 3),
        "water_total_L_per_kWh": round(wue + indirect, 3),
        "water_cooling_L_per_kWh": round(wue + (pue - 1) * site["grid_water_L_per_kWh"], 3),
        "fresh_water_m3_per_MW_year": round(water_L / 1000, 0),
        "sea_withdrawal_m3_per_MW_year": round(withdrawal_L / 1000, 0),
        "peak_overhead": round(peak_over, 3),
        "passive_hours_pct": round(100 * passive_hours / HOURS, 1),
        "chiller_hours": chiller_hours,
        "evap_trim_hours": evap_trim_hours,
        "overheat_hours": overheat_hours,
        "heat_reused_pct": round(100 * reused / (HOURS * load), 1),
        "capex_per_MW": round(capex, -3),
        "rack_kW_supported": ci["rack_kW"],
        "fails": fails,
        "flags": flags,
    }


# ---------------------------------------------------------------- scoring

def site_score(r, site):
    """0-100. Water weighted by local water stress."""
    if r["fails"]:
        return 0.0
    water_impact = r["wue_onsite_L_per_kWh"] * (0.5 + site["water_stress"]) + 0.3 * r["water_indirect_L_per_kWh"]
    water = max(0, 1 - water_impact / 3.0)
    energy = min(max((1.6 - r["pue"]) / (1.6 - 1.03), 0), 1)
    peak = min(max((1.0 - r["peak_overhead"]) / 0.97, 0), 1)
    cost = min(max((2_500_000 - r["capex_per_MW"]) / 1_900_000, 0), 1)
    density = min(r["rack_kW_supported"] / TARGET_RACK_KW, 1)
    return round(100 * (0.35 * water + 0.25 * energy + 0.15 * peak + 0.10 * cost + 0.15 * density), 1)


def evaluate(raw_design, sites, weathers):
    design, problems = clean_design(raw_design)
    results = {sid: simulate(design, sites[sid], weathers[sid]) for sid in sites}
    scores = {sid: site_score(results[sid], sites[sid]) for sid in sites}
    n = len(results)
    avg = lambda k: round(sum(r[k] for r in results.values()) / n, 3)
    summary = {
        "physics_score": round(sum(scores.values()) / n, 1),
        "avg_pue": avg("pue"),
        "avg_wue_onsite": avg("wue_onsite_L_per_kWh"),
        "avg_water_total": avg("water_total_L_per_kWh"),
        "avg_water_cooling": avg("water_cooling_L_per_kWh"),
        "worst_peak_overhead": max(r["peak_overhead"] for r in results.values()),
        "avg_capex_per_MW": round(avg("capex_per_MW"), -3),
        "sites_failed": [results[s]["site"] for s in results if results[s]["fails"]],
        "rack_kW_supported": next(iter(results.values()))["rack_kW_supported"],
        "fail_reasons": sorted({f for r in results.values() for f in r["fails"]}),
    }
    claim_notes = []
    if design.get("claimed_wue") is not None and abs(design["claimed_wue"] - summary["avg_wue_onsite"]) > 0.2:
        claim_notes.append(f"Claimed WUE {design['claimed_wue']} but simulation gives {summary['avg_wue_onsite']}.")
    if design.get("claimed_pue") is not None and abs(design["claimed_pue"] - summary["avg_pue"]) > 0.05:
        claim_notes.append(f"Claimed PUE {design['claimed_pue']} but simulation gives {summary['avg_pue']}.")
    return {"design": design, "input_problems": problems, "claim_notes": claim_notes,
            "sites": results, "site_scores": scores, "summary": summary}


BASELINES = {
    "evaporative_today": {
        "name": "Today's typical: cold plates + cooling towers",
        "chip_interface": "cold_plate", "supply_temp_C": 30, "delta_T_C": 10,
        "heat_rejection": [{"method": "evaporative"}], "trim": "chiller",
    },
    "zero_water_closed_loop": {
        "name": "Microsoft-style zero-water: cold plates + dry coolers + chillers",
        "chip_interface": "cold_plate", "supply_temp_C": 35, "delta_T_C": 10,
        "heat_rejection": [{"method": "dry_cooler", "oversize": 1.0}], "trim": "chiller",
    },
}
