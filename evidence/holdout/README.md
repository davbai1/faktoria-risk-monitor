# May holdout · a blind check for release 2.0

Release 2.0 was written after the release 1.1 error review named every missed frozen and pilot event, so those two sets are not blind for it. This holdout is. It was selected and labelled after the release 2.0 code was committed, by people and tools that never saw the rules, and it was frozen before its first score.

## Order of work

1. Release 2.0 code committed (`engine.py` SHA-256 `52113bff7a30…`, `store.py` `8182b2244f89…`). Neither file changes afterwards.
2. Selection rule written and committed before any labelling: `evaluation/holdout/select.py`, output `mentions.csv`, `provenance.csv`, `selection.json`.
3. Blind labelling (below), written to `gold.csv`, `labels-independent.csv` and `sensitivity.json`.
4. Frozen: `evaluation/holdout/freeze.py` writes `manifest.json`, and `evaluation/score.py` pins its digest. The scorer refuses to run on any changed holdout file.
5. Scored once per release. No rule changes follow from the result.

## Selection

Window: reports first visible 11–31 May 2026, local time. No earlier split uses these dates: dev ends 10 May and the frozen test starts 1 June. Every assessment-log entry in the window is taken when its mention is in the raw feed, the logged borrower equals the feed's matched borrower, and that borrower is active on the day. No hand-picking and no sampling. One entry was already used by the demo and is excluded. Result: **69 reports**: 29 regional news, 26 court registry, 8 aggregator, 6 channel posts.

The HW4 manual-review exclusion used for the earlier splits is not applied: its file (`data-03-bairamkulov.csv`) is not in this checkout. None of its items were used to write release 2.0.

## Labelling

- Two labellers worked independently on every report. Each had only `labelling-protocol.md`, the committee's draft taxonomy and the reports, with the candidate's registry card, its active namesakes and the headlines of earlier reports about it. Neither saw the rules, the code, the course analysts' decisions or the other's labels.
- An adjudicator resolved disagreements with the same material plus the course analysts' original log decisions as a third opinion only (`provenance.csv`). The analysts' log is known to miss namesakes and to mislabel types.
- The labellers and the adjudicator are language models, not people. Each read only the labelling files; the record of files read is kept with the run.
- Agreement: the labellers gave the same material value on 65 of 68 reports they both labelled (Cohen's kappa 0.91); one labeller skipped one report.

Final labels: 27 material reports forming **24 material events**, 42 non-material reports. Identity: 55 about the candidate, 10 about another entity, 4 unclear. The final labels differ from the course analysts' log on 16 reports: 15 the analysts logged as material are namesakes, unclear identities, small first claims, a small creditor's bankruptcy petition, unconfirmed posts or an inspection with no restriction; 1 material claim (7% of exposure, second within two months) the analysts logged as not material. `labels-independent.csv` keeps both labellers' labels and every adjudication note.

## How it is scored

The same metric as the frozen test: an event counts only if the right borrower got an alert within 48 hours of its first sampled report. The primary result uses all 69 reports. A sensitivity run, fixed before the first score, drops the seven reports the adjudicator flagged as uncertain (`sensitivity.json`).

`python3 evaluation/score.py --release 2.0 --split holdout --out <dir>` and `--release 1.1`. Results: [results/holdout](../../results/holdout/README.md).
