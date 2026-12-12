"""Generate every number of the business case and the evidence summary.

Planning inputs come from business/assumptions.json (including the case's one-fifth feed scale);
timings and ratings from business/lookup-times.csv and business/feedback.csv; every measured figure
from the result files under results/ and operations/. No result is typed in.
"""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def rows(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def load(rel):
    return json.loads((REPO / rel).read_text())


def points(a, b):
    return round((a - b) * 100, 1)


def report():
    a = json.loads((HERE / "assumptions.json").read_text())
    times = rows(HERE / "lookup-times.csv")
    feedback = rows(HERE / "feedback.csv")
    scores = load("results/scores.json")
    baseline = load("results/release-1.1/scores.json")
    holdout, holdout_11 = load("results/holdout/scores.json")["holdout"], load("results/holdout/release-1.1/scores.json")["holdout"]
    sensitivity, sensitivity_11 = load("results/holdout/sensitivity.json"), load("results/holdout/release-1.1/sensitivity.json")
    ops_11 = load("operations/results/summary.json")
    ops_20 = load("operations/results-2.0/summary.json")
    raw_pilot = rows(REPO / "evidence/pilot/mentions.csv")
    if len(times) != len(raw_pilot) or {t["mention_id"] for t in times} != {m["mention_id"] for m in raw_pilot}:
        raise ValueError("The timing scenario must reference every audited pilot input once.")

    manual = mean(float(r["manual_minutes"]) for r in times)
    assisted = mean(float(r["assisted_minutes"]) for r in times)
    saved = manual - assisted
    analysts, workdays = a["analysts"], a["workdays_per_year"]
    analyst_days = analysts * workdays
    value_per_lookup = saved * a["analyst_hour_usd"] / 60
    value_per_lookup_per_day = analyst_days * value_per_lookup  # USD/year per one lookup/analyst/day
    plan = a["comparable_lookups_per_analyst_day"]

    feed = 12 * a["licensed_feed_monthly_usd"]
    infra = 12 * a["hosting_monitoring_backups_monthly_usd"]
    maintenance = a["maintenance_hours_year"] * a["maintenance_hour_usd"]
    run = feed + infra + maintenance
    setup = a["setup_hours"] * a["setup_hour_usd"]
    year1_cost = run + setup
    value = round(value_per_lookup_per_day * plan, 2)

    def at(lookups):
        v = round(value_per_lookup_per_day * lookups, 2)
        return {"lookups_per_analyst_day": lookups, "annual_value_usd": v,
                "above_running_cost_usd": round(v - run, 2),
                "first_year_with_setup_usd": round(v - run - setup, 2)}

    def thin(ops):
        cases = ops["daily"]["new_actionable"]["total"]
        days = ops["working_analyst_days"]
        per_day = cases / days
        unique = ops["input_quality"]["all_unique_replayed"]
        return {"model": ops["model"], "unique_reports": unique, "actionable_cases": cases,
                "alert_cases": ops["final_unique_cards_by_route"]["alert"],
                "review_cases": ops["final_unique_cards_by_route"]["review"],
                "notifications": ops["daily"]["notifications"]["total"],
                "review_to_alert_promotions": ops["review_cards_promoted_to_alert"],
                "working_analyst_days": days,
                "calendar_analyst_days": ops["analyst_days"],
                "lookups_per_analyst_workday": round(per_day, 2),
                "upper_bound_if_cases_scale": round(per_day * a["replay_scale_to_production"], 1),
                "noise_reduction_ratio": round(unique / cases, 1),
                "economics": at(per_day) | {"lookups_per_analyst_day": round(per_day, 2)}}

    t11, t20 = thin(ops_11), thin(ops_20)
    t11_per_day = ops_11["daily"]["new_actionable"]["total"] / ops_11["working_analyst_days"]
    t20_per_day = ops_20["daily"]["new_actionable"]["total"] / ops_20["working_analyst_days"]
    replay_per_day = ops_11["input_quality"]["all_unique_replayed"] / (ops_11["analyst_days"] / analysts)

    def workload(ops):
        d = ops["daily"]
        return {"model": ops["model"], "busiest_analyst_day_actionable": d["new_actionable"]["peak"],
                "busiest_analyst_day_alerts": d["first_alert"]["peak"],
                "analyst_days_over_cap": d["notifications"]["analyst_days_over_30"],
                "cap_per_analyst_day": a["alert_cap_per_analyst_day"]}

    hist = ops_11["historical_assessment"]
    be_run = run / value_per_lookup_per_day
    be_y1 = year1_cost / value_per_lookup_per_day
    return {
        **scores,
        "release_1_1_baseline": {k: baseline[k] for k in ("model_version", "engine_sha256", "frozen", "pilot")},
        "recall_comparison": {
            "frozen": {"release_1_1": f"{baseline['frozen']['detected']}/{baseline['frozen']['material_events']}",
                       "release_2_0": f"{scores['frozen']['detected']}/{scores['frozen']['material_events']}",
                       "recall_2_0": scores["frozen"]["recall"]},
            "pilot": {"release_1_1": f"{baseline['pilot']['detected']}/{baseline['pilot']['material_events']}",
                      "release_2_0": f"{scores['pilot']['detected']}/{scores['pilot']['material_events']}",
                      "recall_2_0": scores["pilot"]["recall"]},
            "pilot_minus_frozen_points_2_0": points(scores["pilot"]["recall"], scores["frozen"]["recall"]),
            "pilot_minus_frozen_points_1_1": points(baseline["pilot"]["recall"], baseline["frozen"]["recall"]),
        },
        "holdout_blind_check": {
            "window": [holdout["period_start"], holdout["period_end"]], "reports": holdout["mentions"],
            "release_2_0": f"{holdout['detected']}/{holdout['material_events']}", "recall_2_0": holdout["recall"],
            "release_1_1": f"{holdout_11['detected']}/{holdout_11['material_events']}", "recall_1_1": holdout_11["recall"],
            "alerts_on_nonmaterial_2_0": f"{holdout['alerts_on_nonmaterial_mentions']}/{holdout['nonmaterial_mentions']}",
            "sensitivity_2_0": f"{sensitivity['detected']}/{sensitivity['material_events']}",
            "sensitivity_1_1": f"{sensitivity_11['detected']}/{sensitivity_11['material_events']}",
        },
        "pilot_design": {"simulated": True, "analysts": analysts,
                         "borrowers": len({r["matched_borrower_id"] for r in raw_pilot}), "weeks": 4},
        "survey": {"simulated": True, "respondents": len(feedback), "scale": 5,
                   "mean": mean(int(r["rating_1_to_5"]) for r in feedback), "responses": feedback},
        "historical_timing": {"material_events": hist["adjudicated_material_events"],
                              "unambiguous_events": hist["unambiguous_historically_logged_events"],
                              "assessed_within_48h": hist["timely_48h"],
                              "share": round(hist["timely_48h"] / hist["unambiguous_historically_logged_events"], 3),
                              "excluded": hist["excluded"]},
        "economics": {
            "timing_simulated": True, "lookups_timed": len(times),
            "manual_mean_minutes": manual, "assisted_mean_minutes": assisted, "minutes_saved": saved,
            "planning_lookups_per_analyst_day": plan,
            "planning_lookups_note": "Planning value, not measured. March 2027 counts real checks on the full feed.",
            "march_2027_target_lookups_per_analyst_day": a["march_2027_target_lookups_per_analyst_day"],
            "annual_value_usd": value,
            "annual_value_formula": f"{analysts} x {plan} x {workdays} x ({saved:g}/60) x ${a['analyst_hour_usd']}",
            "running_cost": {"licensed_feed_usd": feed, "infrastructure_usd": infra,
                             "maintenance_usd": maintenance, "total_usd": run},
            "annual_run_usd": run, "setup_usd": setup, "year1_cost_usd": year1_cost,
            "annual_budget_usd": a["annual_budget_usd"],
            "annual_value_above_run_usd": round(value - run, 2),
            "year1_net_usd": round(value - run - setup, 2),
            "minutes_returned_per_analyst_day": plan * saved,
            "break_even_lookups_per_analyst_day_running_cost": round(be_run, 2),
            "break_even_lookups_per_analyst_day_year_one": round(be_y1, 2),
            "break_even_year_one_rounded": round(be_y1, 1),
            "cash_saving_usd": 0, "avoided_losses_counted_usd": 0, "headcount_change": 0,
            "historical_loss_usd": a["historical_loss_usd"],
            "years_of_year_one_cost_one_such_loss_covers": round(a["historical_loss_usd"] / year1_cost),
            "years_of_running_cost_one_such_loss_covers": round(a["historical_loss_usd"] / run),
            "value_of_one_lookup_per_analyst_day_usd_per_year": value_per_lookup_per_day,
            "thin_feed_one_lookup_per_case": {"release_1_1": t11, "release_2_0": t20},
            "feed_scale": {"production_mentions_per_day": a["production_mentions_per_day"],
                           "replay_mentions_per_calendar_day": round(replay_per_day),
                           "replay_scale_to_production": a["replay_scale_to_production"]},
            # Round planning values from assumptions.json plus three computed points, kept unrounded:
            # the thin replay (cases / analyst-workdays), its scaled upper bound and the year-one break-even.
            "sensitivity": sorted(
                [at(x) | {"basis": "planning value"} for x in a["sensitivity_lookups_per_analyst_day"]]
                + [at(t11_per_day) | {"basis": f"thin replay, release 1.1: {t11['actionable_cases']} cases / "
                                                f"{t11['working_analyst_days']} analyst-workdays"},
                   at(be_y1) | {"basis": "break-even, first year with setup"},
                   at(t20_per_day) | {"basis": f"thin replay, release 2.0: {t20['actionable_cases']} cases / "
                                                f"{t20['working_analyst_days']} analyst-workdays"},
                   at(t20_per_day * a["replay_scale_to_production"])
                   | {"basis": f"release 2.0 replay scaled {a['replay_scale_to_production']}x"},
                   at(t11_per_day * a["replay_scale_to_production"])
                   | {"basis": f"thin replay scaled {a['replay_scale_to_production']}x (upper bound)"}],
                key=lambda row: row["lookups_per_analyst_day"]),
            "workload_vs_cap": {"release_1_1": workload(ops_11), "release_2_0": workload(ops_20)},
            "assumptions": a,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    target = parser.parse_args().out
    output = json.dumps(report(), indent=2, ensure_ascii=False) + "\n"
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(output, encoding="utf-8")
    else:
        print(output, end="")
