# Blind check on the May holdout

**On 24 material events from dates no earlier split used, release 2.0 alerted the right borrower within 48 hours for 16 (66.7%). Release 1.1 alerted for 13 (54.2%).** The frozen test (92.3%) and the pilot (95.2%) overstate how release 2.0 does on new data, because it was written after their misses were known. This is the number to plan with until the March 2027 audit.

| Release | All 69 reports, 24 events | Pre-registered sensitivity: 62 reports, 21 events | Alerts on non-material reports |
|---|---:|---:|---:|
| **risk-rules/2.0.0** | **16 / 24 = 66.7%** (95% CI 47–82%) | 16 / 21 = 76.2% (55–89%) | 1 of 42 |
| risk-rules/1.0.0 (release 1.1) | 13 / 24 = 54.2% (35–72%) | 13 / 21 = 61.9% (41–79%) | 1 of 42 |

For comparison, with the same interval method: frozen test 24/26 = 92.3% (76–98%), pilot 20/21 = 95.2% (77–99%). The intervals are wide because the samples are small, and the frozen and August intervals describe sets release 2.0 was fitted to. On the holdout, release 2.0 caught three events release 1.1 missed (H010, H015, H024) and lost none; three events are too few to be conclusive (exact McNemar p = 0.25, `results/intervals.json`).

How the holdout was built, labelled and frozen: [evidence/holdout](../../evidence/holdout/README.md). Two corrections to that file, which is pinned by the holdout digest and therefore left unchanged: line 3 says the labelling was done "by people and tools", but all labellers and the adjudicator were language models, as its own labelling section states; and the record of files each labeller read is in the session log of the run, not in the repository. The packet the labellers received is rebuilt byte for byte by `evaluation/labelling/packet.py`. The HW4 manual-review exclusion used for the earlier splits could not be applied (its file is not in this checkout), so a few holdout reports may have been looked at during the course's earlier name-matching work; none was used to write release 2.0. Per-report predictions: [holdout-mentions.csv](holdout-mentions.csv); per-event decisions: [holdout-events.csv](holdout-events.csv); best route per event: [routing-breakdown.csv](routing-breakdown.csv); sensitivity: [sensitivity.json](sensitivity.json). Release 1.1 tables: [release-1.1](release-1.1/).

## Where the eight missed events went

None is deleted: four stayed in review and four in the searchable archive.

| Cause | Events | What happened |
|---|---|---|
| Borrower history outside the sample | H002, H020 | A small claim is material because it is the second within two months, but the earlier claim is not in the sample. The scorer starts every split with an empty history, so the repeat rule cannot see it. In production the history would be there. Both went to review. |
| Risk wording the rules do not know | H005, H008, H022 | "Moves assets to a new company", "most lines idle", "suppliers not paid since March". Archived as no risk signal. The labellers placed the first two under negative coverage, a type without a committee definition. |
| Registry record without a tax ID | H003 | The borrower's registry row has no tax ID, so the tax ID printed in the filing was treated as another company's and the report was archived. A defect, inherited from release 1.1. |
| Name only, no location | H001 | An aggregator copy names Haldor Cargo with no city or industry, so identity stayed open and it went to review. |
| Undefined risk type without a stated effect | H007 | A court upheld a licence revocation; the source states no effect on operations, so the interim test sent it to review, as designed. |

The one false alert (M6229147) is a small trade creditor's bankruptcy petition for $13,645, filed but not accepted. The taxonomy says to assess such petitions by the petitioner and the amount; both releases alert on every bankruptcy petition for an identified borrower.

## What we do with this

The holdout is now spent: it was scored once and stays frozen. We do not change the rules and score it again, because a second score after a fix would no longer be blind. The causes above go into the next release, which must be measured on new data:

- read borrower history from the registry and the case log, so the repeat rule and the "second signal within two months" work on the first report in a sample;
- treat a printed tax ID as foreign only when the registry has a tax ID to compare with;
- assess bankruptcy petitions by petitioner and amount, as the taxonomy says;
- add wording for asset transfers, idle plants and unpaid suppliers after the committee defines negative coverage in January.

The March 2027 audit, on a full quarter of new data with a zero-miss target, decides whether the system can expand. Until then, manual monitoring stays.

Reproduce: `python3 evaluation/score.py --release 2.0 --split holdout --out <dir>` (and `--release 1.1`), then `python3 evaluation/holdout/sensitivity.py --results <dir> --out <dir>`. `python3 verify.py` checks all of it.
