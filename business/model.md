# What one minute of analyst time is worth

All dollars are USD. The six simulated pilot analysts worked across the same August 3–30, 2026 replay as the quality sample. The 48 paired lookup durations and the six anonymous ratings are authored scenario data, permitted by the assignment. No person was surveyed or timed. Actual classifier outcomes were computed from the course evidence. A lookup means checking a candidate against the register and opening its source; it excludes a full credit assessment.

| Decision input | Basis |
|---|---|
| 250 workdays per year, six analysts, $48/hour | October team pitch and case. A false alarm costs $20 for 25 minutes, equivalent to $48/hour. |
| Three minutes saved per comparable lookup | Paired simulation on the same 48 labelled pilot inputs, each attributed to its registry owner. Mean manual lookup 8.25 minutes, assisted 5.25. One-to-one rows in lookup-times.csv. |
| 10 comparable lookups per analyst on each workday after adoption | Utilisation assumption. Mean analyst time released would be 30 minutes/day. The case says manual monitoring was skipped on 40% of workdays. Count actual lookups including zero days before using this assumption in a funding decision. |
| Licensed feeds $1,300/month, hosting and monitoring $300/month | Planning allowances for a single modest hosted instance, encrypted backups and monitoring. No vendor quote or contract is supplied in the course pack. |
| Maintenance 200 h/year at $48/h | Planning estimate for updating connectors, maintaining rules and handling feed incidents.|
| One-time build/integration 400 h at $50/h | Estimated design, implementation, registry/credit integration, testing and training. The individual HW2 matcher estimate was $25–45k in year one for a narrower scope. The previous Architecture submission was unavailable; these line items reconstruct a complete cost model for this design. |

## What the pilot volume supports

The full four-week replay produced **514 distinct actionable cards**. One went from review to alert, yielding 515 notifications. Count the card once. Assume each card triggers one comparable lookup and the team clears all arrivals, including weekend arrivals, across 20 workdays. This gives 514 ÷ (6 × 20) = **4.28 lookups per analyst per workday**.

At that volume the annual value of freed time is 514 ÷ 20 × 250 × (3/60) × $48 = **$15,420**. Annual operating cost is 12 × ($1,300 + $300) + 200 × $48 = **$28,800**. The resulting annual shortfall is **$13,380**, or **$33,380 in year one** including $20,000 for setup.

Operating break-even requires **8 comparable lookups per analyst per workday**, or **960 lookups across a four-week period** for the six analysts. At the observed card volume that would require 1.87 comparable lookups per card. The feed preferentially thinned routine and repeated mentions, so workload at full scale must be measured directly. The shadow team can record comparable lookups, minutes per lookup and all zero-activity days over its next four weeks.

## What a higher-use rollout would require

At the planning assumption of ten lookups per person per working day, annual capacity = 6 × 10 × 250 × (3/60) × $48 = **$36,000**. Year-one outlay = **$48,800** of the case's **$120,000** approved annual envelope.

| Comparable lookups per analyst per workday | Gross capacity/year | Less annual operating spend | Less operating spend and setup in year one |
|---:|---:|---:|---:|
| 4.28 (one lookup per observed card, calculated before rounding) | $15,420 | −$13,380 | −$33,380 |
| 6 | $21,600 | −$7,200 | −$27,200 |
| 8 | $28,800 | $0 | −$20,000 |
| 10 | $36,000 | +$7,200 | −$12,800 |

This values time available for other risk work. The shadow pilot books zero cash savings and zero avoided defaults. The institution has neither a measured reduction in default probability nor a headcount reduction. The original $11m historical loss motivates the decision; it is excluded from benefit. With the recall gate missed, preserve manual coverage and validate timings, utilisation and feed price before any rollout.

The post-pilot question was “How useful was the monitoring queue for reviewing a potential borrower event?” on a 1 (not useful) to 5 (very useful) scale. One simulated response per analyst is in feedback.csv, including the negative feedback and its operational implication.
