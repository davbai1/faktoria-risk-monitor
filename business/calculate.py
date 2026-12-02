"""Combine the frozen benchmark and explicit pilot scenario assumptions."""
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


def report():
    assumptions = json.loads((HERE / "assumptions.json").read_text())
    times = rows(HERE / "lookup-times.csv")
    feedback = rows(HERE / "feedback.csv")
    scores = json.loads((REPO / "results/scores.json").read_text())
    operations = json.loads((REPO / "operations/results/summary.json").read_text())
    raw_pilot = rows(REPO / "evidence/pilot/mentions.csv")
    if len(times) != len(raw_pilot) or {t["mention_id"] for t in times} != {m["mention_id"] for m in raw_pilot}:
        raise ValueError("The timing scenario must reference every audited pilot input once.")
    manual = mean(float(r["manual_minutes"]) for r in times)
    assisted = mean(float(r["assisted_minutes"]) for r in times)
    saved = manual-assisted
    analyst_days = assumptions["analysts"] * assumptions["workdays_per_year"]
    value_per_lookup = saved * assumptions["analyst_hour_usd"] / 60
    annual = round(analyst_days * assumptions["comparable_lookups_per_analyst_day"] * value_per_lookup, 2)
    run = 12 * (assumptions["licensed_feed_monthly_usd"] + assumptions["hosting_monitoring_backups_monthly_usd"])
    run += assumptions["maintenance_hours_year"] * assumptions["maintenance_hour_usd"]
    setup = assumptions["setup_hours"] * assumptions["setup_hour_usd"]
    # Spread every case entering either queue, including weekend arrivals, across
    # the desk's weekdays. A promotion is still the same case.
    actionable = operations["daily"]["new_actionable"]["total"]
    pilot_analyst_days = operations["working_analyst_days"]
    lookups_per_day = actionable / pilot_analyst_days
    pilot_capacity = round(lookups_per_day * analyst_days * value_per_lookup, 2)
    break_even_per_day = run / (analyst_days * value_per_lookup)
    packet_economics = {
        "distinct_actionable_cards": actionable,
        "working_analyst_days": pilot_analyst_days,
        "assumed_comparable_lookups_per_card": 1,
        "lookups_per_analyst_workday": round(lookups_per_day, 2),
        "annual_capacity_usd": pilot_capacity,
        "annual_capacity_less_run_usd": pilot_capacity - run,
        "year1_capacity_less_run_and_setup_usd": pilot_capacity - run - setup,
        "break_even_comparable_lookups_in_pilot_window": round(break_even_per_day * pilot_analyst_days, 2),
        "break_even_comparable_lookups_per_card": round(break_even_per_day * pilot_analyst_days / actionable, 2),
    }
    return {**scores, "pilot_design": {"simulated": True, "analysts": assumptions["analysts"],
             "borrowers": len({r["matched_borrower_id"] for r in raw_pilot}), "weeks": 4},
            "survey": {"simulated": True, "respondents": len(feedback), "scale": 5,
                       "mean": mean(int(r["rating_1_to_5"]) for r in feedback), "responses": feedback},
            "economics": {"timing_simulated": True, "lookups_timed": len(times), "manual_mean_minutes": manual,
                          "assisted_mean_minutes": assisted, "minutes_saved": saved, "annual_capacity_usd": annual,
                          "annual_run_usd": run, "setup_usd": setup, "year1_cost_usd": setup+run,
                          "annual_capacity_net_usd": annual-run, "year1_capacity_net_usd": annual-run-setup,
                          "break_even_lookups_per_analyst_day": round(break_even_per_day, 2),
                          "one_lookup_per_observed_card": packet_economics,
                          "assumptions": assumptions}}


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
