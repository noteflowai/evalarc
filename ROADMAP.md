# EvalArc roadmap

Updated: 2026-12-30 · Owner: NoteFlowAI maintainer · Review: weekly; reassess priorities monthly.

This proposed roadmap supersedes the priorities in the earlier [version roadmap](docs/roadmap.md). Now / Next / Later is a sequence of evidence gates, not a release-date promise.

## Status 2026-12-30

- Latest release: v0.23.14. 2 stars, 1 unique visitor in the last 14 days (GitHub traffic).
- This file was last dated 2026-09-29. The nightly controller treats a roadmap older than 35 days as stale and then allows fixes only. The releases from 2026-11-07 to 2026-12-26 are all fixes, mostly naming one malformed input field at a time.
- No outside first-use attempt or real export from another team is recorded (EA-01, EA-03).
- The sections below this one were not re-reviewed today; their dates say when they were.

**Next quarter:** EA-01 first. Take one Inspect AI and one promptfoo or JUnit export made by the real tool, gate them from a clean checkout, and write down every lost field and unsupported case. For EA-02, do not ship another single-field message: check all remaining fields of one format in one change, or change nothing. No new import format or provider before EA-01 has its evidence.

**Order set 2026-12-30, from the user's side:** first, have three engineers gate an export of their own in CI (EA-01). The invitation is a public or direct message and needs the owner's approval before it is sent.

Later candidate, not verified: read Inspect's default `.eval` log before Python 3.14 without a manual `inspect log dump`, if it can be done without adding a required dependency (EA-01).

## User and outcome

For an engineer changing an agent or model, answer **which important behaviors regressed, what evidence supports that decision, and should this change pass CI?**

Keep the recorded-input → comparable checks → understandable report → explicit gate workflow small, offline-capable and provider-neutral.

## Current baseline

Reviewed `91e3d63` / v0.16.0. Import, per-check comparison, report/gate workflows, judge stability and model/recorded-decision examples already exist. The earlier roadmap ending around v0.12 is no longer an accurate inventory of missing functionality.

External CI adoption, decision time and false-alarm rates are unmeasured here. Synthetic fixtures and live-model examples must remain separately labeled.

## External evidence and positioning — reviewed 2026-09-29

[Inspect AI](https://inspect.aisi.org.uk/), [promptfoo](https://www.promptfoo.dev/docs/intro/) and [Langfuse](https://langfuse.com/docs/evaluation/overview) already cover substantial evaluation, comparison and regression workflows; Langfuse also documents CI regression gates. “Evaluation plus CI” is not a sufficient product distinction.

EvalArc already imports Inspect, promptfoo and JUnit. Its [export fixtures](examples/results-diff/README.md) exercise real format versions with scripted replies; they do not establish model quality or external adoption. The testable opportunity is a small offline decision layer across existing exports that preserves per-check identity, missing coverage and provenance. [Inspect issue #5434](https://github.com/UKGovernmentBEIS/inspect_ai/issues/5434) reports interrupted/missing samples and misleading error handling; use it as a test-design lead, without assuming EvalArc fixes the upstream defect.

For EA-01/EA-03, compare the native report/gate with EvalArc on the same permitted baseline/candidate exports, including a failed or incomplete run. Measure setup effort, correct release decisions, explanation time and false alarms. Seek three independent workflows within 30 days. If native tooling is sufficient, narrow EvalArc to the demonstrated interchange gap or maintain it without adding another evaluation stack.

Practices from Anthropic's "Demystifying evals for AI agents" are mapped to commands in [Agent evaluations, mapped](docs/agent-evals.md). Most of the offline measurement it describes is now covered, with partial and uncovered parts listed there; what remains needs people and data: annotator agreement and judge calibration on a permitted labeled corpus (EA-04), tasks drawn from real failures, and independent first-use and reviewer timing (EA-01, EA-03).

## Now

| ID | Outcome | Acceptance evidence |
| --- | --- | --- |
| EA-01 | An engineer gates an existing evaluation without rewriting it | Test one Inspect AI and one promptfoo/JUnit path against permitted real exports. Document field loss, identity matching and unsupported cases. A clean checkout produces the expected report and CI exit code; observe three first-use attempts. |
| EA-02 | Missing evidence cannot look like an improvement | Build a stable regression corpus containing added/removed checks, unequal coverage, malformed records, duplicate IDs and non-comparable runs. The gate explains inconclusive cases rather than silently passing them. Reuse existing coverage logic. |
| EA-03 | Reviewers understand why a gate fired | Show the smallest reproducible example, source provenance, threshold and uncertainty for each blocking finding. Measure time to locate the cause; trial target is under ten minutes on a known regression. |

## Next

| ID | Outcome | Entry and exit gates |
| --- | --- | --- |
| EA-04 | Judge calibration has measured value | Begin only with a labeled, permitted corpus. Separate train/calibration and held-out evaluation; report disagreement, false positives, false negatives and missing judgments. Do not claim broad benchmark superiority from scripted examples. |
| EA-05 | Evidence transfers across specialized tools | Version a small import/export contract with Robot Reel and the automation controller. Accept recorded evidence without taking over robot replay, execution or publication. Demonstrate backwards-compatible fixtures. |

## Later

Add provider adapters only in response to a concrete user dataset and a maintainer willing to test compatibility. Hosted dashboards, model training and a general orchestration engine are outside the current product.

## Measures and review

- Establish a baseline from three independent evaluation workflows; record setup time and blockers.
- Track repeated gate use, reviewer decision time and false alarms on labeled cases.
- Count a report as useful when it changes or confirms a real engineering decision with evidence. Report volume alone is not success.
- If users repeatedly ignore a gate, examine calibration and explanation before adding import formats.
- Publish limitations and evidence changes with releases; retain input hashes and gate configuration.

## Task and release policy

One active milestone. Every proposed change links its milestone ID, user problem, reproduction and acceptance check. Maintenance, documentation that resolves an observed blocker, and a justified no-change outcome are valid. Existing CLI compatibility, regression tests and exact-version package checks remain release requirements. Automated work must not manufacture a feature to satisfy a daily count.
