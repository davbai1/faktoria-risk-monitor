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

Annual capacity at steady use = 6 × 10 × 250 × (3/60) × $48 = **$36,000**. Annual operating cost = 12 × ($1,300 + $300) + 200 × $48 = **$28,800**. Setup = **$20,000**. Year-one outlay = **$48,800** of the case's **$120,000** approved annual envelope.

| Comparable lookups per analyst per workday | Gross capacity/year | Less annual operating spend | Less operating spend and setup in year one |
|---:|---:|---:|---:|
| 6 | $21,600 | −$7,200 | −$27,200 |
| 8 | $28,800 | $0 | −$20,000 |
| 10 | $36,000 | +$7,200 | −$12,800 |

This values time available for other risk work. The shadow pilot books zero cash savings and zero avoided defaults. The institution has neither a measured reduction in default probability nor a headcount reduction. The original $11m historical loss motivates the decision; it is excluded from benefit. With the recall gate missed, preserve manual coverage and validate timings, utilisation and feed price before any rollout.

The post-pilot question was “How useful was the monitoring queue for reviewing a potential borrower event?” on a 1 (not useful) to 5 (very useful) scale. One simulated response per analyst is in feedback.csv, including the negative feedback and its operational implication.
