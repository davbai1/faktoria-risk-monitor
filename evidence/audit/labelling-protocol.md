# Labelling protocol: Faktoria Capital evaluation set

You label public reports about borrowers of Faktoria Capital, a lender. All companies, people, places and outlets are fictional. Your labels become the answer key for an evaluation set. Work only from the files in this folder: `protocol.md` (this file), `taxonomy.md` (the risk committee's draft event taxonomy) and `items.json` (the reports). Do not open, search or read any other file or folder on this machine, and do not use the internet.

## What each item contains

- The report as the source returned it: `timestamp` (local time it became visible), `source_type` (`court_registry`, `regional_news`, `news_aggregator`, `industry_channel` = public messenger channel), `source_name`, `headline` (channel posts have none; court items carry the case card) and `snippet`.
- `candidate_borrower`: the registry borrower that a name-matching script linked to this report. The script compares strings only. About 60% of raw matches are about the wrong company: another entity with the same or a similar name, or the word used in its ordinary meaning.
- `registry_namesakes_active_that_day`: other registry borrowers whose name shares the distinctive word.
- `earlier_reports_about_candidate_last_60_days`: headlines of earlier reports about the candidate, for borrower history.

## What to decide for each item

1. **about_candidate**: is the report about the candidate borrower itself?
   - `yes` only when the text supports it: a matching tax ID, the exact legal name, or the name together with a matching registered city, region or industry. Watch for namesakes, for a different legal form or a longer name ("Trading House X" is not "X"), and for the borrower appearing as the claimant rather than the defendant.
   - `no` when the text points to another entity or uses the word in its ordinary meaning.
   - `unclear` when the text cannot tell (for example a bare short name with namesakes in the registry and nothing else).
2. **material** (1 or 0): 1 only if the report is about the candidate borrower AND describes a material event under the committee's general principle and the definitions in `taxonomy.md`: a reasonable credit officer would want to reconsider the limit, the monitoring regime or the rating. Materiality depends on the type of event, its size against our exposure to the borrower (`exposure_usd`), and recent history (a second signal within about two months counts more). Otherwise 0.
   - For the four types whose definition is still open (regulatory restriction, licence problems, negative audit opinion, negative media), use the general principle. As examples of what meets it: a documented loss of an operating licence, an enforced shutdown of the only plant, or an auditor resignation together with a working-capital deficit.
   - A report whose identity is `unclear`, or an unconfirmed post with no verified material consequence, is 0 even if the event would matter. Say so in the reason.
   - Follow-up entries of a court case already assessed (hearing dates, postponements) are 0 unless the outcome changes the picture.
3. **event_type**: the taxonomy type the report describes (use the taxonomy names), or `none`.
4. **event_key**: a short key that is the same for every report in this file that describes the same real-world event for the same borrower (for example the borrower ID plus a docket number, or plus a short description). Distinct creditors, distinct borrowers or distinct happenings are distinct events. Reprints and follow-ups of the same happening share a key. Give every item a key, material or not.
5. **expected_route**: how the item should be handled with the information available at that moment: `alert` (a material event with evidence about this borrower), `review` (real uncertainty an analyst should look at), or `dismiss` (not about the borrower, or clearly not material).
6. **reason**: one sentence with the evidence behind your labels.

Label every item. Be consistent: two reports that say the same thing get the same labels.
