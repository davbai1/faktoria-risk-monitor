# Releases, data and stand-ins

The current rules are **risk-rules/2.0.0** in `engine.py`. The first evaluated rules, **risk-rules/1.0.0**, are kept byte for byte in `engine_v1.py` (SHA-256 starts with `7a6a9d1ad5ad`); tags `benchmark-lock-v1`, `demo-day-v1.0.0` and `demo-day-v1.1.0` mark the earlier releases. The data version is **faktoria-evidence-2026-12-02-v1**. The rules use source text, tax ID, legal name, location, industry, active dates, exposure and the draft risk rules. They never read answer keys. All evaluation inputs, labels, exclusions, source IDs and SHA-256 hashes are included. [Sampling and provenance](../evidence/README.md) · [Data manifest](../evidence/manifest.json)

| Production component or measurement | What this release uses |
|---|---|
| Registry API and weekly updates | A versioned CSV with 1,426 distinct borrower IDs across the course window, including historical active dates. In production it reads the registry API that Faktoria's IT already has, with no setup per borrower. |
| Court, news and channel ingestion | Timestamped course-source CSVs (the court registry, news and industry channels). The workspace can also collect approved RSS/Atom feeds. A licensed feed is in the running cost ($15,600 a year). No web scraping. |
| Monitoring intelligence | Local rules, source grouping and an optional local model (Qwen3 4B through Ollama) whose proposals must quote the source. No outside API. Archived reports stay searchable. |
| Authentication, signatures and audit | A typed analyst identifier and an append-only journal in local SQLite. Real UTC recording time is stored apart from source-local replay time. A local single-user demonstration, without SSO, cryptographic signatures or tamper-resistant retention. |
| Credit-system event flag | A SQLite credit-flag table. Watch and escalation require analyst confirmation. A prior flag stays in force while the analyst reassesses new evidence. |
| Human operations | The inspector reply and the anonymous payroll post in case three are authored for the demo. The other demo reports are unchanged course records. |
| Pilot and economics | A retrospective August replay of synthetic course data: 48 adjudicated reports and, separately, 13,953 operational reports. Six simulated ratings and 48 simulated paired lookup timings. Feed pricing, workload and engineering costs are planning assumptions. No production deployment or booked savings. |
