# August audit: how precise are the alerts, and what hides in the archive?

Recall tables answer "did we catch the known events?". They do not answer two questions a reviewer asks next: when the system raises an alert, is it right, and how much does the archive hide? This audit answers both for release 2.0 on the August replay (3–30 August 2026, 13,953 reports).

| Question | Sample | Result | 95% CI |
|---|---|---:|---:|
| Of release 2.0's alert cases, how many are material events about the right borrower? | All 82 alert cases | **80 / 82 = 97.6%** | 92–99% |
| Of the reports release 2.0 archives, how many are material? | 60 of 13,554 archived reports, fixed hash sample | **2 / 60 = 3.3%** | 0.9–11% |

**Alerts are trustworthy.** Two of 82 alert cases were not material, and both were about the right company:

- M4180066 is a partial award on a court case first registered on 23 July, before the replay window. The rules saw a new docket in August and alerted. As a follow-up it should have gone to review.
- M8138819 is a $625 claim (0.9% of exposure). The repeat rule raised it because another filing had arrived two days earlier, though the claim is negligible.

**The archive is mostly noise, but not only noise.** 58 of the 60 sampled archived reports are namesakes, ordinary words or events that are not material. Two are material:

- M9117940: Talmirmon Dairy is banned from supplying schools and hospitals, and chains pull its yogurt. The rules do not know the wording "banned from supplying", and no other report about this borrower reached an analyst. This is a real miss.
- M7166727: a planned departure of the Halnov Frost head. It is material only as a second signal after the company lost its licence. Other reports about the same management change did reach the review queue.

Scaled to the whole archive, 3.3% would mean roughly 450 of 13,554 archived reports are material (interval 125–1,540). Many of these will be reprints of events that reached an analyst through another report, so the number of missed events is smaller. The sample of 60 is too small to say how much smaller. This is the strongest reason for the March 2027 audit to sample the archive at scale. The case's committee wants zero misses, and only an archive audit can show them.

## Method

1. **Selection, committed before labelling** (`09f3d24`). `evaluation/audit/select.py` replays the August feed with release 2.0. It takes the first alerting report of every alert case (82) and the 60 archived reports with the lowest `sha256("archive-audit-v1|" + mention_id)`. Both groups are mixed in hash order, and `strata.csv`, which says which report came from which group, stays out of the labelling packet.
2. **Blind labelling.** Two independent labellers saw only the labelling protocol, the committee's draft taxonomy and the 142 reports with registry context. They did not see the route, the reason or the group. Both are language models; both labelled all 142 reports. They agreed on materiality for 139 of 142 (Cohen's kappa 0.96), and an adjudicator resolved the three splits and six identity splits. All labels and notes are in `evidence/audit/labels-independent.csv`.
3. **Frozen before scoring** (`b36594e`). `evaluation/audit/score.py` checks the pinned manifest digest and computes the table above.

Per-report labels with the group they came from: [alerts.csv](alerts.csv). Numbers: [audit.json](audit.json). Reproduce: `python3 evaluation/audit/score.py --out <dir>`. `python3 verify.py` checks it.
