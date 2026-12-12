"""Claims ledger: every number said on Demo Day, tied to the file that produces it and checked.

Each claim names where it is said (speaker or slide), the value as said, and an expression over
the generated result files. `--check` fails if any computed value differs from the value as said.
`--markdown docs/claims.md` writes the reviewer's table. Facts that come from the case itself
(not from our code) are listed with their source and marked as case facts.

    python3 evaluation/claims.py --check
    python3 evaluation/claims.py --markdown docs/claims.md
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def rows(rel):
    with (ROOT / rel).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def pct(x, digits=1):
    return f"{100 * x:.{digits}f}%"


def num(x):
    return f"{x:,.0f}"


def usd(x):
    return f"${x:,.0f}"


def frac(block):
    return f"{block['detected']}/{block['material_events']}"


def namespace():
    summary = load("evidence/summary.json")
    economics = summary["economics"]
    registry = rows("evidence/borrowers.csv")
    demo = {r["mention_id"]: r for r in rows("evidence/demo/mentions.csv")}
    return {
        "scores": load("results/scores.json"), "base": load("results/release-1.1/scores.json"),
        "holdout": load("results/holdout/scores.json")["holdout"],
        "holdout_11": load("results/holdout/release-1.1/scores.json")["holdout"],
        "ops11": load("operations/results/summary.json"), "ops20": load("operations/results-2.0/summary.json"),
        "audit": load("results/audit/audit.json"), "iv": load("results/intervals.json"),
        "s": summary, "e": economics, "a": economics["assumptions"], "demo": demo,
        "active_on": lambda day: sum(1 for r in registry if r["active_from"] <= day <= (r["active_to"] or "9999")),
        "analysts": len({r["analyst_id"] for r in registry}),
        "pct": pct, "num": num, "usd": usd, "frac": frac, "round": round,
    }


# (where it is said, what is claimed, value as said, expression or None for a case fact, source)
CLAIMS = [
    ("Slide 1, Speaker 1", "Committee target for assessing a material event", "48 hours", None,
     "Course pack README: the 48-hour rule"),
    ("Slide 2, Speaker 1", "Analysts", "6", "str(analysts)", "evidence/borrowers.csv (distinct analyst_id)"),
    ("Slide 2, Speaker 1", "Borrowers watched", "900", "str(active_on('2026-08-31'))",
     "evidence/borrowers.csv, active on 31 Aug 2026 (the case's 'now' is 1 Sep)"),
    ("Slide 2, Speaker 1", "Raw mentions a day in production", "2,500", "num(a['production_mentions_per_day'])",
     "business/assumptions.json (from the case)"),
    ("Slide 2, Speaker 1", "Mentions about the wrong company", "60%", None, "Faktoria casebook, exhibits 2-3"),
    ("Slide 2, Speaker 1", "Working days without monitoring", "40%", None, "Faktoria casebook (analysts' estimate)"),
    ("Slide 2, Speaker 1", "Loss on one borrower", "$11,000,000", "usd(a['historical_loss_usd'])", "business/assumptions.json"),
    ("Slide 5, Speaker 3", "Frozen test reports", "49", "str(scores['frozen']['mentions'])", "results/scores.json"),
    ("Slide 5, Speaker 3", "Frozen test events caught", "24/26", "frac(scores['frozen'])", "results/scores.json"),
    ("Slide 5, Speaker 3", "Frozen test recall", "92.3%", "pct(scores['frozen']['recall'])", "results/scores.json"),
    ("Slide 5, Speaker 3", "Pilot reports", "48", "str(scores['pilot']['mentions'])", "results/scores.json"),
    ("Slide 5, Speaker 3", "Pilot events caught", "20/21", "frac(scores['pilot'])", "results/scores.json"),
    ("Slide 5, Speaker 3", "Pilot recall", "95.2%", "pct(scores['pilot']['recall'])", "results/scores.json"),
    ("Slide 5", "Pilot above frozen test", "+2.9 pts",
     "f\"+{s['recall_comparison']['pilot_minus_frozen_points_2_0']} pts\"", "evidence/summary.json"),
    ("Slide 5, Speaker 3", "Pilot borrowers", "37", "str(s['pilot_design']['borrowers'])", "evidence/summary.json (from evidence/pilot/mentions.csv)"),
    ("Slide 5, Speaker 3", "Analyst portfolios in the pilot", "6", "str(s['pilot_design']['analysts'])", "evidence/summary.json"),
    ("Q&A", "Recall before release 2.0 (pilot)", "52.4%", "pct(base['pilot']['recall'])", "results/release-1.1/scores.json"),
    ("Q&A", "False alerts on non-material reports (test, pilot)", "0, 0",
     "f\"{scores['frozen']['alerts_on_nonmaterial_mentions']}, {scores['pilot']['alerts_on_nonmaterial_mentions']}\"",
     "results/scores.json"),
    ("Repo only", "May holdout events caught, release 2.0", "16/24", "frac(holdout)", "results/holdout/scores.json"),
    ("Repo only", "May holdout recall, release 2.0", "66.7%", "pct(holdout['recall'])", "results/holdout/scores.json"),
    ("Repo only", "May holdout recall, release 1.1", "54.2%", "pct(holdout_11['recall'])",
     "results/holdout/release-1.1/scores.json"),
    ("Repo only", "Release 2.0 alert cases that are material", "80/82",
     "f\"{audit['alert_precision']['material']}/{audit['alert_precision']['alert_cases']}\"", "results/audit/audit.json"),
    ("Repo only", "Alert precision, release 2.0", "97.6%", "pct(audit['alert_precision']['precision'])", "results/audit/audit.json"),
    ("Repo only", "Material reports in an archive sample of 60", "2/60",
     "f\"{audit['archive_sample']['material']}/{audit['archive_sample']['sampled']}\"", "results/audit/audit.json"),
    ("Repo only", "95% interval, May holdout recall", "47-82%",
     "f\"{iv['recall']['holdout_2_0']['ci95'][0]*100:.0f}-{iv['recall']['holdout_2_0']['ci95'][1]*100:.0f}%\"", "results/intervals.json"),
    ("Repo only", "Labeller agreement on materiality, holdout / audit (Cohen's kappa)", "0.91 / 0.96",
     "f\"{iv['labeller_agreement_on_materiality']['holdout']['kappa']:.2f} / {iv['labeller_agreement_on_materiality']['audit']['kappa']:.2f}\"",
     "results/intervals.json"),
    ("Repo only", "Holdout events caught by release 2.0 only / 1.1 only; exact McNemar p", "3 / 0; p = 0.25",
     "f\"{iv['holdout_release_2_0_vs_1_1']['only_release_2_0']} / {iv['holdout_release_2_0_vs_1_1']['only_release_1_1']}; p = {iv['holdout_release_2_0_vs_1_1']['p_value']:g}\"",
     "results/intervals.json"),
    ("Slide 6, Speaker 4", "Reports in the August replay", "13,953",
     "num(ops11['input_quality']['all_unique_replayed'])", "operations/results/summary.json"),
    ("Slide 11, Speaker 4", "Cases in the August replay (release 1.1)", "514",
     "str(ops11['daily']['new_actionable']['total'])", "operations/results/summary.json"),
    ("Speaker 4", "Less noise", "27x", "f\"{round(ops11['input_quality']['all_unique_replayed'] / ops11['daily']['new_actionable']['total'])}x\"",
     "operations/results/summary.json"),
    ("Slide 11", "Automatic alert cases", "45", "str(ops11['final_unique_cards_by_route']['alert'])", "operations/results/summary.json"),
    ("Slide 11", "Additional cases for review", "469", "str(ops11['final_unique_cards_by_route']['review'])", "operations/results/summary.json"),
    ("Slide 11", "Notices across the cases", "515", "str(ops11['daily']['notifications']['total'])", "operations/results/summary.json"),
    ("Slide 11", "Cases moved from review to alert", "1", "str(ops11['review_cards_promoted_to_alert'])", "operations/results/summary.json"),
    ("Slide 11, Q&A", "Notices on the busiest analyst-day", "11", "str(ops11['daily']['notifications']['peak'])", "operations/results/summary.json"),
    ("Repo only", "Cases in the August replay (release 2.0)", "325", "str(ops20['daily']['new_actionable']['total'])",
     "operations/results-2.0/summary.json"),
    ("Q&A", "Reports a day in the replay (one fifth of 2,500)", "498", "str(e['feed_scale']['replay_mentions_per_calendar_day'])",
     "evidence/summary.json"),
    ("Q&A", "Calendar analyst-days / workdays in the replay", "168 / 120",
     "f\"{ops11['analyst_days']} / {ops11['working_analyst_days']}\"", "operations/results/summary.json"),
    ("Q&A", "Cases per analyst-workday in the thin replay", "4.28",
     "str(e['thin_feed_one_lookup_per_case']['release_1_1']['lookups_per_analyst_workday'])", "evidence/summary.json"),
    ("Slide 6, Q&A", "Upper bound if cases scale 5x", "21",
     "str(round(e['thin_feed_one_lookup_per_case']['release_1_1']['upper_bound_if_cases_scale']))", "evidence/summary.json"),
    ("Slide 6, Speaker 4", "Planned checks per analyst per workday", "15", "str(e['planning_lookups_per_analyst_day'])",
     "business/assumptions.json"),
    ("Slide 6, Speaker 4", "Minutes saved per check", "3", "f\"{e['minutes_saved']:g}\"", "business/lookup-times.csv (48 pairs)"),
    ("Q&A", "Minutes per lookup, manual / with the tool", "8.25 / 5.25",
     "f\"{e['manual_mean_minutes']:g} / {e['assisted_mean_minutes']:g}\"", "business/lookup-times.csv"),
    ("Q&A", "Minutes back per analyst per day", "45", "f\"{e['minutes_returned_per_analyst_day']:g}\"", "evidence/summary.json"),
    ("Slide 6, Speaker 4", "Analyst time freed per year", "$54,000", "usd(e['annual_value_usd'])", "evidence/summary.json"),
    ("Slide 6, Speaker 4", "Running cost per year", "$28,800", "usd(e['annual_run_usd'])", "evidence/summary.json"),
    ("Slide 10", "Licensed feed / infrastructure / maintenance", "$15,600 / $3,600 / $9,600",
     "' / '.join(usd(e['running_cost'][k]) for k in ('licensed_feed_usd', 'infrastructure_usd', 'maintenance_usd'))",
     "evidence/summary.json"),
    ("Slide 6, Speaker 4", "Freed above running cost", "+$25,200", "'+' + usd(e['annual_value_above_run_usd'])", "evidence/summary.json"),
    ("Slide 10", "Setup, once", "$20,000", "usd(e['setup_usd'])", "evidence/summary.json"),
    ("Slide 10, Speaker 5", "Year-one cost", "$48,800", "usd(e['year1_cost_usd'])", "evidence/summary.json"),
    ("Slide 10, Speaker 5", "Annual budget", "$120,000", "usd(e['annual_budget_usd'])", "business/assumptions.json"),
    ("Slide 6, Speaker 4", "First full year with setup", "+$5,200", "'+' + usd(e['year1_net_usd'])", "evidence/summary.json"),
    ("Slide 6, Speaker 4", "Break-even, running cost (checks/day)", "8",
     "f\"{e['break_even_lookups_per_analyst_day_running_cost']:g}\"", "evidence/summary.json"),
    ("Slide 10, Q&A", "Break-even, first year with setup (checks/day)", "13.6", "str(e['break_even_year_one_rounded'])",
     "evidence/summary.json"),
    ("Q&A", "Years of running cost one $11M loss would pay for", "more than 200 (382)",
     "f\"more than 200 ({e['years_of_running_cost_one_such_loss_covers']})\"", "evidence/summary.json"),
    ("Q&A", "Seconds per article at 2,500 a day", "more than 30 (34)",
     "f\"more than 30 ({86400 // a['production_mentions_per_day']})\"", "arithmetic: 86,400 s / 2,500"),
    ("Slide 7, Speaker 4", "Usefulness rating, six simulated analysts", "4.0/5", "f\"{s['survey']['mean']:.1f}/5\"",
     "business/feedback.csv"),
    ("Slide 9, Q&A", "Historical cases assessed within 48 hours", "15/20",
     "f\"{s['historical_timing']['assessed_within_48h']}/{s['historical_timing']['unambiguous_events']}\"",
     "evidence/summary.json (from operations/results/summary.json)"),
    ("Slide 8, Speaker 5", "Alert cap per analyst per workday", "30", "str(a['alert_cap_per_analyst_day'])", "business/assumptions.json"),
    ("Speaker 2, case 1", "Claim amount in the bank case", "$369",
     "'$369' if '$369' in demo['M3844402']['snippet'] else 'missing'", "evidence/demo/mentions.csv"),
    ("Speaker 2, case 2", "Customer's share of shipments", "48%",
     "'48%' if '48%' in demo['M9521623']['snippet'] else 'missing'", "evidence/demo/mentions.csv"),
]


ASSUMPTION = ("Raw mentions a day in production", "Loss on one borrower", "Planned checks per analyst per workday",
              "Annual budget", "Alert cap per analyst per workday")
SIMULATED = ("Minutes saved per check", "Minutes per lookup, manual / with the tool", "Usefulness rating, six simulated analysts")
DERIVED = ("Minutes back per analyst per day", "Analyst time freed per year", "Running cost per year",
           "Licensed feed / infrastructure / maintenance", "Freed above running cost", "Setup, once", "Year-one cost",
           "First full year with setup", "Break-even, running cost (checks/day)", "Break-even, first year with setup (checks/day)",
           "Years of running cost one $11M loss would pay for", "Seconds per article at 2,500 a day")
SOURCE_TEXT = ("Claim amount in the bank case", "Customer's share of shipments")


def kind_of(what, expr):
    if expr is None:
        return "case fact"
    for kind, names in (("assumption", ASSUMPTION), ("simulated", SIMULATED), ("derived", DERIVED), ("source text", SOURCE_TEXT)):
        if what in names:
            return kind
    return "measured"


def evaluate():
    ns = namespace()
    results = []
    for where, what, said, expr, source in CLAIMS:
        computed = eval(expr, {"__builtins__": {"str": str, "round": round}, **ns}) if expr else None  # noqa: S307
        status = "case fact" if expr is None else ("match" if computed == said else "MISMATCH")
        results.append({"where": where, "claim": what, "said": said, "computed": computed, "status": status,
                        "kind": kind_of(what, expr), "source": source})
    return results


def markdown(results):
    kinds = {}
    for r in results:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    lines = ["# Claims ledger", "",
             "Every number from the Demo Day talk and the deck, plus the repository's own extra results (marked *Repo only*), "
             "with the file that produces it and the value the code computes today. "
             "`python3 evaluation/claims.py --check` recomputes the table and fails on any difference; `python3 verify.py` runs it with every other check.", "",
             "Kinds: *measured* comes from scoring or replaying data; *derived* is arithmetic on assumptions and measurements; "
             "*assumption* is a planning input; *simulated* comes from the course's simulated timings or survey; "
             "*source text* is checked in the demo reports; *case fact* comes from the course casebook and is not computed.", "",
             f"{len(results)} rows: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) + ". "
             f"{sum(r['status'] == 'MISMATCH' for r in results)} mismatches.", "",
             "| Where | Claim | Said | Computed | Kind | Status | Source |", "|---|---|---|---|---|---|---|"]
    for r in results:
        computed = "—" if r["computed"] is None else r["computed"]
        source = f"`{r['source']}`" if r["source"].startswith(("evidence", "results", "operations", "business")) else r["source"]
        lines.append(f"| {r['where']} | {r['claim']} | {r['said']} | {computed} | {r['kind']} | {r['status']} | {source} |")
    return "\n".join(lines) + "\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--markdown", type=Path)
    args = cli.parse_args()
    results = evaluate()
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(results), encoding="utf-8")
    bad = [r for r in results if r["status"] == "MISMATCH"]
    for r in bad:
        print(f"MISMATCH {r['where']}: {r['claim']}: said {r['said']}, computed {r['computed']}")
    kinds = {}
    for r in results:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"{len(results) - len(bad)} of {len(results)} claims hold; " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())))
    if args.check and bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
