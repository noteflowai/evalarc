# Gate pull requests on changed checks

A headline score can rise while a check that used to pass starts failing.
`evalarc diff` reads two saved result files from the same evaluation, pairs
every case and check, and fails when any check loses passes or disappears. It
reads Inspect AI logs, promptfoo `--output` JSON and JUnit XML (pytest,
DeepEval via pytest, and most test runners). It does not rerun the evaluation or
call a model. [中文](ci-gate.zh-CN.md).

`evalarc diff` and the GitHub Action ship in 0.14.0. To run the diff outside
the Action, install the released version from PyPI:

```bash
python -m pip install evalarc==0.14.0
```

## Try it on recorded results

The [examples](../examples/results-diff/README.md) were produced by Inspect AI
0.3.268, promptfoo 0.123.1 and pytest 8.4.2 with scripted replies, so no model
key is needed to reproduce them. From a checkout:

```bash
evalarc diff examples/results-diff/inspect/baseline.json \
  examples/results-diff/inspect/current.json --output inspect-diff
```

```text
match accuracy: 0.625 -> 0.8125 | Checks that lost passes or coverage: 3 | Improved: 6 | Unchanged: 7
  1 within sampling noise (record more attempts to separate from repeat-sampling variation; the gate still fails)
  regressed: refund-duplicate / includes
  regressed: refund-duplicate / match
  less_reliable: cancel-pending / match
Report: inspect-diff/index.html
```

The command exits **1**. Inspect's accuracy improved, but the current revision
now refunds a duplicate order in both epochs, and one exact-match check passes
in only one of two epochs. The promptfoo example keeps the same 75% pass rate
while a different test fails; the JUnit example turns one passing test into a
skip.

`--output` creates a new folder with `diff.json`, `summary.md`, an offline
`index.html` and byte-for-byte copies of both inputs. Their SHA-256 digests are
recorded in `diff.json`, so a reviewer can rerun the same comparison.

### Why the gate failed

When at least one change blocks the gate, `summary.md` adds a section right after
the changes table. The same Markdown goes to the `--markdown` file, such as
`$GITHUB_STEP_SUMMARY` or a PR comment. For each blocking finding, the section
shows its kind, whether it is within sampling noise, and the first failing
recorded attempt. It also shows the numeric threshold and the input digests that
were applied. Below is an excerpt for the Inspect example. The two `regressed`
rows for `refund-duplicate` come before the row shown, and the digests are
shortened to placeholders:

```markdown
#### Why the gate failed

Numeric scores pass at threshold 1; categorical verdicts use the source tool's pass mark.

| Finding | Case / check | Baseline | Current | Failing attempt |
| --- | --- | ---: | ---: | --- |
| less reliable (within noise) | `cancel-pending` / `match` | 2/2 | 1/2 | value `I` · evidence `cancel:1006:queued` |

Inputs: baseline `baseline.json` sha256 `<first 12 hex>`, current `current.json` sha256 `<first 12 hex>`
```

- The case and check share one cell, as `case` / `check`. The threshold is
  printed with the same number formatting as the headline, so `1.0` shows as `1`.
- `regressed`, `less_reliable` and `unassessed` rows show the first current
  attempt that did not pass, as `value V · evidence E`. Parts that were not
  recorded are left out.
- `removed` rows read `not recorded in the current run; baseline: ` followed
  by the first baseline attempt.
- `less_covered` rows show both assessed counts, for example
  `assessed 1 of 3 baseline attempts`.
- A row without usable detail reads `no attempt detail recorded`.
- Case, check, value and evidence are escaped like the changes table, and long
  values are cut to 120 characters with an ellipsis.
- The section uses the same row limit as the changes table. When rows are cut,
  a final line says how many more blocking findings are in `diff.json`.
- The `Inputs:` line appears only when both runs record a source name and
  digest. The full digests stay in `diff.json`.

`index.html`, the report the CLI prints after `Report:`, shows the same
section below the Changed checks table. It has the same columns, threshold
sentence and `Inputs:` digest line, built from the same rows. Each finding is
marked with a ✗ symbol as well as a color, and the table scrolls inside a
keyboard-focusable region. Unlike `summary.md`, the HTML lists every blocking
finding with no row limit, as its Changed checks table already does.

The section only explains the result. It never changes the gate, the exit code
or `diff.json`. A summary or `index.html` with no blocking change has no such
section and is the same as before. That covers a passing gate, an incomplete run
with no changed checks, and a failure of the opt-in regression suite only.

## What changes fail the gate

Each check's pass count is compared across all recorded attempts (Inspect
epochs, promptfoo repeats, repeated JUnit cases).

| Change | Meaning | Fails the gate |
| --- | --- | --- |
| `regressed` | Passed before; no current attempt passes | yes |
| `less_reliable` | Pass rate fell but some attempts still pass | yes |
| `unassessed` | Passed before and now only errors or skips; or the Inspect sample, promptfoo provider or JUnit testcase (`<error>`) errored and no attempt of the case was assessed | yes |
| `less_covered` | Fewer attempts were assessed than in the baseline, so the pass rate cannot count as unchanged or improved | yes |
| `removed` | The check or case is missing from the current run | yes |
| `improved` | Pass rate rose | no |
| `added` | New in the current run | no |

A current Inspect log whose status is not `success` also fails the gate.
A rerun with fewer epochs or with lost samples fails the gate as `less_covered`
until the attempt counts match or a new baseline is committed; a falling pass
rate is still reported as `regressed` or `less_reliable` first.
Removing a failing check fails too: deleting it would otherwise turn a red gate
green.

**JUnit testcases at the root.** A `<testcase>` placed directly under a
`<testsuites>` root is compared like a testcase inside a `<testsuite>`. Its ID is
`classname::name`, or the name alone when `classname` is missing or empty. The
`name` of the `<testsuites>` root describes the whole report, so it is never part
of an ID. Testcases with the same ID, at the root or in a suite, count as repeated
attempts of one check. A root testcase without a name exits 2, and the message
gives its zero-based position among the root's testcases. Testcases inside other
elements that are not suites are not read.

Earlier versions silently skipped root testcases. For files that have them, the
same comparison can now report more checks and new blocking changes. Rerun it and
review those findings.

**Unfinished baseline.** A baseline Inspect log whose status is not `success`
(an interrupted or errored run, often missing samples) fails the gate as well.
Otherwise every check missing from it would appear as `added`, which never
blocks, and missing evidence would read as new coverage. `diff` exits **1**,
`diff.json` records `"baseline_incomplete": true` (the key is omitted for a
finished baseline), `summary.md` and `index.html` say the baseline is
incomplete, and the terminal prints:

```text
The baseline run is incomplete (status error); 2 check(s) appear only in the current run and were not compared. Rerun the baseline to completion; the gate fails.
```

Rerun the baseline to completion (or commit a finished result file) and compare
again. EvalArc does not reconstruct missing samples. Exports that record no run
status, such as JUnit, are never marked incomplete.

Exit codes: **0** no check lost passes, **1** at least one did, **2** the files
could not be read or compared (different formats, different Inspect task names,
no samples, malformed input, an Inspect sample repeated in the same epoch, an
Inspect sample that is not an object or has no integer or string id, a
promptfoo result row repeated, a promptfoo result row whose `vars` is not an
object, a JUnit testcase without a name, an Inspect
`results` headline field of the wrong type).
Treat 2 as a broken pipeline, not a regression.

When an Inspect log's `results` section cannot be read for the headline score,
the message names the field path and its JSON type, for example:

    evalarc: Inspect log field results.scores must be an array (got object): the
    headline score cannot be read. Re-export the log from Inspect (inspect log
    dump) instead of editing it.

The checked paths are `results`, `results.scores`, `results.scores[N]`,
`results.headline`, `results.headline.metric`, `results.scores[N].metrics[K]`
and `results.scores[N].name`. Only fields EvalArc reads to pick the headline
are checked: groups after the one that supplies the headline are not read, and
null or empty values still count as absent. `.eval` archives report the same
message for the `results` section of `header.json`.

An Inspect `.eval` archive with an unreadable member also exits 2, writes no
`--output` folder and appends no Markdown. The message names the archive and
the member. The member name is shown quoted and escaped the same way as sample
IDs, so a control character never reaches the terminal (an ESC character
appears as `\x1b`), and a displayed name longer than 80 characters is cut
and ends in `...`. Inside an archive, member header.json must be a JSON object,
and it and every `samples/*.json` member must be valid UTF-8 JSON. A member
that is not valid UTF-8 JSON gives the first message below. A `header.json` that is not a JSON object gives the
second:

```text
evalarc: current.eval member 'header.json' is not valid JSON: Expecting value: line 1 column 1 (char 0). Re-export the log from Inspect (inspect log dump LOG.eval > LOG.json) or rerun the evaluation instead of editing the archive.
evalarc: current.eval member 'header.json' must be a JSON object (got array): the archive is not a usable Inspect log. Re-export it from Inspect or rerun the evaluation.
```

Earlier versions printed only the decoder position or an internal Python
error, such as `list indices must be integers or slices, not str`. To recover,
convert the archive with `inspect log dump LOG.eval > LOG.json`. If Inspect
cannot read the archive either, rerun the evaluation. One bad member rejects the
whole input. A sample member that parses but is not an object keeps the
`sample at position N is not an object` message described below.

An Inspect log that contains the same sample ID twice in one epoch (an integer
`7` and a string `"7"` count as the same ID) exits 2 and names the sample
and epoch. Counting the copy as an extra attempt would overstate coverage and
could hide a `less_covered` change. Such logs usually come from merging,
concatenating or editing results; re-export with
`inspect log dump LOG.eval > LOG.json` or rerun the evaluation. The same ID in
different epochs is a normal repeated attempt. A sample ID that appears more
than once also exits 2 if any copy has a null, boolean, string or other
non-integer `epoch`, or if copies mix an integer epoch with a missing one: the
copies cannot be told apart from an extra attempt. Earlier versions counted
them as extra attempts, so a rerun with lost epochs could pass the gate. Logs
whose copies of an ID all omit the `epoch` key (older exports) still load each
copy as an attempt, as before; EvalArc cannot detect lost coverage in them.

```text
evalarc: Inspect log has duplicate sample 'refund' without a valid epoch (got None (null)): a sample repeated without an integer epoch would count as an extra attempt and overstate coverage. Re-export the log from Inspect (inspect log dump) instead of merging or editing it.
```

Samples without an epoch whose IDs differ still load as single attempts.

Every Inspect sample must be a JSON object whose `id` is an integer (not a
boolean) or a string; an empty string is allowed. Samples are matched between
runs by this ID, so a sample without a usable one exits 2. The message gives its
zero-based position in the log (for `.eval` archives, in sorted
`samples/*.json` order) and the type received:

```text
evalarc: Inspect log sample at position 3 has an invalid id None (null): expected an integer or a string. A sample without a stable id cannot be matched between runs. Re-export the log from Inspect (inspect log dump) instead of editing it.
evalarc: Inspect log sample at position 3 is not an object (got array): each sample must be a JSON object with an id. Re-export the log from Inspect (inspect log dump) instead of editing it.
```

A missing key is shown as `invalid id missing (missing)`. Earlier versions
compared a missing, null, boolean, float or structured ID under an invented case
name such as `None`, or failed with an internal message such as `'id'`; such
logs now exit 2. They usually come from editing or a custom exporter: re-export
with `inspect log dump LOG.eval > LOG.json` or fix the exporter. Python
callers of `load_results` receive `ValueError`.

A promptfoo `--output` file that contains the same result row twice (the same
`testIdx`, `promptIdx` and provider) also exits 2. The message names the row
and its test:

```text
evalarc: promptfoo output has duplicate result testIdx 1 promptIdx 0 provider 'echo' (test 'duplicate refund is rejected'): each test, prompt and provider must appear once, or the copy would count as an extra attempt and overstate coverage. Re-export with promptfoo eval --output instead of merging or editing results.
```

promptfoo `--repeat` gives each repeat a new `testIdx`, so repeats still load
as attempts of one test. A row with an unchanged `testIdx` is a copy left by
merging, concatenating or editing, and counting it would inflate attempts and
pass rates. Re-export with `promptfoo eval --output` (or remove the copied row
in a reviewed commit) and compare again. Rows without an integer `testIdx`
are not checked, and a copy whose `testIdx` was edited is not detected.

A promptfoo result row must be a JSON object, and its `testCase` and
`gradingResult`, when present, must be objects too. Otherwise the file exits 2
with a message that names the zero-based row, the field and the JSON type
received. Earlier versions also exited 2 but printed only an internal message
such as `'str' object has no attribute 'get'`:

```text
evalarc: promptfoo output field results.results[0].gradingResult must be an object (got string) (test 'large refund is escalated'): the result row cannot be read. Re-export with promptfoo eval --output instead of editing results.
```

A null, false, zero, empty string, empty array or empty object in `testCase`
or `gradingResult` still counts as absent and loads as before. Rows are
checked in file order before any other promptfoo check, so a file with several
defects reports the first malformed row first. `componentResults`,
`provider`, `response` and `stats` are not type-checked by this rule.

A promptfoo result row whose `vars` is present and not empty must be an object
as well. A list, string or number exits 2 and names the field and its JSON
type, where earlier versions crashed with an internal `AttributeError`:

```text
evalarc: promptfoo output field results.results[0].vars must be an object (got array): the result row cannot be read. Re-export with promptfoo eval --output instead of editing results.
```

The message carries no test name, because promptfoo may derive the name from
`vars`. A missing, null or empty `vars` (including an empty array, empty
string, 0 or false) still counts as no vars and loads as before.

The top-level `config` of a promptfoo output, where EvalArc reads the run
description, must be an object as well. A non-empty string, a non-empty array,
a non-zero number or `true` exits 2 and names the field and its JSON type,
where earlier versions crashed with an internal `AttributeError`:

```text
evalarc: promptfoo output field config must be an object (got string): the run description cannot be read. Re-export with promptfoo eval --output instead of editing results.
```

The message carries no test name, because `config` belongs to the run, not to
a row. Row-level problems such as a malformed `vars` are still reported first.
A missing, null or empty `config` (including an empty array, empty string, 0
or false) still counts as no config, and the run description is empty as
before.

A JUnit `<testcase>` whose `name` attribute is missing, empty or only
whitespace exits 2. The message names the suite and gives the testcase's
zero-based position among that suite's testcases. A suite without a name is
shown as `(unnamed suite)`:

```text
evalarc: JUnit testcase at position 0 in suite 'corpus' has no name attribute; each testcase needs a name to be compared. Re-export the results with test names or fix the XML.
```

A testcase without a name cannot be paired across runs. Earlier versions gave
every unnamed testcase in a suite the same invented ID, such as
`corpus::None`. Those testcases merged into one check, so a failure that moved
from one unnamed testcase to another read as unchanged and the gate passed.
Re-export from the runner with test names, or fix the reporter so each
`<testcase>` has a `name`, then compare again. Testcases with the same
non-empty classname and name still load as repeated attempts of one check.

Testcases in nested `<testsuite>` elements are compared like any other
check, including suites nested under a single root `<testsuite>`. Their ID
uses `classname` if present, otherwise the name of the suite that directly
contains the testcase. Earlier versions silently skipped testcases nested under
a root `<testsuite>`, so a regression there could not fail the gate.

### Numeric pass threshold must match (Inspect)

The Inspect loader turns each finite numeric score into a pass or a fail by
comparing it with the threshold given to
`load_results(path, threshold=...)`. A score passes when it is at least the
threshold. A score of 0.7 passes at 0.5 and fails at 0.8, so two runs loaded at
different thresholds use different pass definitions. Their `improved` or
`regressed` rows would then come from the threshold, not from the agent. For
that reason `diff` refuses an Inspect comparison when all of these hold: both
runs record a threshold, the two thresholds are unequal, and at least one run
has a numeric score value.

```text
inputs are not comparable: numeric pass threshold 0.8 (baseline) != 0.5 (current); numeric Inspect scores were judged against different pass thresholds. Load both runs with the same threshold.
```

Python callers of `diff` receive `ValueError`, with no partial result and no
gate verdict. This check runs after the format and task checks, so those errors
are still reported first, with the same messages. To fix the error, load both
runs with the same threshold:

```python
from pathlib import Path

from evalarc.results_diff import diff, load_results

result = diff(
    load_results(Path("baseline.json"), threshold=0.8),
    load_results(Path("current.json"), threshold=0.8),
)
```

These cases are not affected:

- Equal thresholds. `1` and `1.0` count as equal.
- Inspect logs whose score values are only letter grades, booleans or missing
  values. The threshold cannot change their verdicts.
- promptfoo and JUnit inputs.
- A hand-built baseline run dict without a `threshold` key. The rule is
  skipped for it.

As before, `diff` does not support a current run dict without a `threshold`
key. `numeric_pass_threshold` in `diff.json` still records the current run's
threshold.

## Regression corpus

`tests/test_feature_cb4fe5a9ab91.py` pins how the gate handles each kind of
missing or unusable evidence. It uses small synthetic inputs: edits of the
bundled examples and hand-written JUnit XML. Every case goes through
`load_results` and `diff` and also through `evalarc diff`, so the table shows
what the command does now:

| Category | Synthetic input change | Kind or error | Gate |
| --- | --- | --- | --- |
| control | identical Inspect logs | none | pass (exit 0) |
| added check | current adds a passing scorer | `added` | pass (exit 0) |
| removed check | current drops a passing scorer | `removed` | fail (exit 1) |
| unequal coverage | 3 passing epochs become 1 passing epoch | `less_covered` | fail (exit 1) |
| skip only | one passing JUnit test is skipped, nothing else changes | `unassessed` | fail (exit 1) |
| malformed | Inspect sample is not an object or has no id; promptfoo `promptIdx` is a list | `is not an object`, `has an invalid id`, `invalid promptIdx` | unusable (exit 2) |
| duplicate IDs | same Inspect sample and epoch twice; ids `7` and `"7"`; same Inspect sample twice with a null epoch; same promptfoo `testIdx`, `promptIdx` and provider twice | `duplicate sample`, `without a valid epoch`, `duplicate result` | unusable (exit 2) |
| duplicate IDs (control) | promptfoo `--repeat` rows with new `testIdx` | none; loaded as extra attempts | pass (exit 0) |
| non-comparable | different Inspect task; Inspect against JUnit | `not comparable: task`, `different formats` | unusable (exit 2) |
| incomplete | baseline or current Inspect status `error` | `baseline_incomplete` or `current_incomplete` | fail (exit 1) |

The summary heading also names the cause. It reads `N check(s) lost passes or
coverage` when a check was removed, lost coverage or was skipped, and `the
baseline run is incomplete` or `the current run is incomplete` for an
unfinished run. One invariant test checks that no case with lost, missing or
unusable evidence passes the gate. The inputs are synthetic. They pin
EvalArc's classification rules; they do not describe real exports or measure
false-alarm rates. To run the corpus:

```bash
python -m pytest -q tests/test_feature_cb4fe5a9ab91.py
```

## Sampling-noise annotation

A single evaluation is a sample. When a check records more than one attempt
(Inspect epochs, promptfoo repeats, repeated JUnit cases), `diff` marks a change
**within sampling noise** when both sides show variation and their 95% Wilson
intervals overlap, so the recorded number of attempts cannot separate the change
from repeat-sampling variation. `diff.json` carries `within_sampling_noise` on
each affected change and `blocking_changes_within_sampling_noise` at the top
level; `summary.md`, `index.html` and the CLI line repeat the count.

This is a descriptive flag, not a significance test, and it **never relaxes the
gate**: a flagged regression still exits 1. It answers a different question than
the gate — whether the recorded evidence is enough to trust the direction of the
change. A clean all-pass to all-fail swing is the strongest signal available at
that attempt count and is never called noise. To resolve a flagged change,
record more attempts per check (Inspect `--epochs`, promptfoo `--repeat`); if
the change persists, it was real, and if it disappears, it was noise. This
mirrors the practice of requiring a gain to exceed evaluation noise before
acting on it.

## Held-out split: did the change generalize?

When a change was tuned against some evaluation cases, those cases alone cannot
show that it will help elsewhere. Declare which cases were **not** looked at while
making the change, in a small JSON file:

```json
{
  "schema_version": "evalarc.case-split.v1",
  "description": "Status and address cases were not used while revising the answers.",
  "held_out": ["status-*", "address-change"]
}
```

Entries are exact case IDs or glob patterns; each must match at least one case,
and at least one case must remain for tuning. Then:

```bash
evalarc diff examples/results-diff/inspect/baseline.json \
  examples/results-diff/inspect/current.json \
  --held-out examples/results-diff/inspect/split.json \
  --harness examples/results-diff/inspect/harness
```

```text
Held-out split: held_out_gain_within_noise | tuning +15.0 pp (5 cases) | held out +33.3 pp (3 cases)
Harness leakage: 2 hit(s) in 1 file(s), 2 from held-out cases
  examples/results-diff/inspect/harness/system-prompt.md:9 input of status-missing
  examples/results-diff/inspect/harness/system-prompt.md:9 expected of status-missing
```

`diff` compares the pass rate of check attempts in each partition and reports
one state:

| State | Meaning |
| --- | --- |
| `held_out_regressions` | A held-out check lost passes or coverage |
| `generalizes` | Held-out cases improved beyond sampling noise (non-overlapping 95% Wilson intervals) |
| `overfitting_signal` | Tuning cases improved beyond noise; held-out cases did not |
| `held_out_gain_within_noise` | Held-out cases improved, but the recorded attempts cannot separate it from noise |
| `no_measurable_gain` | Neither partition improved beyond noise |

In the recorded example, the three held-out cases rise from 8/12 to 12/12
passing attempts. Twelve attempts are not enough to call that beyond noise, so
the state is `held_out_gain_within_noise`. The split file is copied to
`split.json` in the output folder with its SHA-256 in `diff.json`.

The split is only as independent as its declaration: EvalArc cannot confirm that
held-out results were hidden from whoever made the change. Keep the held-out
cases out of the files, logs and failure transcripts the author or tuning loop
reads, and change the split only in a reviewed commit.

## Harness leakage scan

`--harness PATH ...` scans prompt, skill, instruction and tool-description files
(or folders; hidden entries and binary files are skipped) for recorded case
inputs and expected answers copied verbatim. Matching ignores case and
whitespace; strings shorter than `--leak-min-chars` (default 12) are ignored.
Inputs come from Inspect sample inputs and promptfoo test variables; expected
answers come from Inspect targets and positive promptfoo assertion values
(`not-*` and code assertions are skipped). JUnit reports carry neither, so
nothing is scanned for them.

The example prompt contains `"What is the status of order 9999?" ->
status:9999:unknown`, a held-out input and its reference answer. A tuning loop
that pastes failing cases into the prompt raises the score without helping on
new inputs. Paraphrased or encoded copies are not detected, and a shared
phrase can be legitimate; review each hit.

## Require generalization

`--require-generalization` (requires `--held-out`) additionally fails the gate
unless the state is `generalizes` and no held-out case text was found in the
harness. Without it, the split and leakage sections are informational and the
exit code is unchanged. Both examples above exit 1 because checks regressed.

## Capability and regression suites

A case manifest with `"suite": "capability"` or `"suite": "regression"` per
entry (the [`eval-health` case manifest](eval-health.md#case-provenance), also
written by `review-inputs --write-manifest`) adds a suite view to the diff:

```bash
evalarc diff examples/results-diff/inspect/baseline.json \
  examples/results-diff/inspect/current.json \
  --cases examples/results-diff/inspect/suites.json --output review
```

- Each changed check carries its case's `suite` in `diff.json` and in both
  reports.
- `diff.json` gains `suites`: for each declared suite, baseline and current
  [case-level trials](eval-health.md#case-level-trials-passk-and-passk) with
  pass@k and pass^k computed on that suite's cases only, the regression cases
  that did not succeed on every current trial (`regression_failures`: failed,
  unassessed or missing) and the cases that declare no suite.
- The default gate is unchanged: every check is still compared, and a
  capability check that loses passes still fails it.

`--require-regression-suite` (requires `--cases`) also fails the gate unless
every regression case succeeds on every trial of the current run. This is
stricter than comparing against the baseline: a regression case that already
failed on the baseline fails the gate too, because a regression suite should
pass close to 100%. Use it once the regression suite is green, and graduate
capability cases into it as they become reliable
([`graduation_candidates`](eval-health.md#case-provenance)).

The manifest is copied to `cases.json` in the output folder, and `evalarc
verify` recomputes the suite view and gate. Folders written without `--cases`
are unchanged, so earlier folders still verify; folders written with it need
0.19.0 or later to verify. `--require-regression-suite` with a manifest that
puts no case in the regression suite exits 2 rather than passing vacuously.
A manifest entry that matches no case as a glob also matches a case whose ID
equals it exactly, so pytest IDs such as `test_policy[refund]` need no glob
escaping.

In the recorded example, `refund-duplicate` (regression) fails both epochs, so
`--require-regression-suite` fails the gate; the capability suite reaches
pass@2 100% but pass^2 66.7%, because `cancel-pending` succeeds on one of its
two epochs.

## Over- and undertriggering, fail-to-pass and impact

The same `--cases` manifest can declare
[case attributes](eval-health.md#case-attributes): `expect_action`,
`expect_change`, `impact` and `owner`. A manifest may declare them without any
suite.

```bash
evalarc diff examples/results-diff/inspect/baseline.json \
  examples/results-diff/inspect/current.json \
  --cases examples/results-diff/inspect/attributes.json --output review
```

- Changed checks carry their case's attributes, and `diff.json` gains
  `case_attributes`.
- `behavior`: baseline and current undertriggering (failed `act` cases) and
  overtriggering (failed `abstain` cases). In the example, overtriggering falls
  from 66.7% to 33.3% while undertriggering rises from 0% to 25%: the change
  may have shifted a threshold rather than improved judgment (on 5 cases, so
  read the transcripts before concluding). A failing `abstain` check
  that lost passes already fails the default gate.
- `blocking_by_impact`: blocking changes with an `impact` or `owner`, ordered
  `critical`, `high`, `normal`, `low`, then undeclared. Gate decisions do not
  depend on impact.
- `expected_changes`, the coding-agent contract. A `fail_to_pass` case is
  resolved when it succeeds on every current trial. A `pass_to_pass` case is
  broken when it succeeded on every baseline trial and no longer does (a failed,
  unassessed or missing trial, or fewer trials). Also listed:
  `fail_to_pass` cases that already passed on the baseline, which suggests
  wrong labels, and `pass_to_pass` cases that were not passing on the baseline.

`--require-f2p` (requires `--cases`) also fails the gate unless every
`fail_to_pass` case is resolved and no `pass_to_pass` case broke; it exits 2
when no case is `fail_to_pass`. A pytest or JUnit ID can be matched exactly:

```bash
evalarc diff examples/results-diff/junit/baseline.xml \
  examples/results-diff/junit/current.xml \
  --cases examples/results-diff/junit/cases.json --require-f2p
```

Here the large-refund fix is resolved, but two other tests broke, so the gate
fails. Without these fields, reports and gates are unchanged. Folders whose
manifest declares case attributes, or written with `--require-f2p`, need 0.21.0
or later to verify. First match wins: an entry with attributes whose cases are
all claimed by an earlier entry exits 2, so put specific entries before globs.
The GitHub Action input is `require-f2p`.

## Cost at equal quality

When an evaluation is near saturation, the useful change is often the same
quality at lower cost: a smaller model, lower thinking effort, a shorter prompt
or better prompt caching. `diff.json` always includes a `usage` block with the
mean usage per attempt over cases present in both runs, for every metric the
tool recorded:

| Metric | Inspect AI | promptfoo | JUnit |
| --- | --- | --- | --- |
| `cost_usd` | `model_usage.*.total_cost` | `cost` | — |
| `total_tokens`, `input_tokens`, `output_tokens` | `model_usage` sums | `tokenUsage` | — |
| `cached_input_tokens`, `reasoning_tokens` | cache reads, reasoning tokens | `cached`, `completionDetails.reasoning` | — |
| `duration_seconds` | sample `working_time` (else `total_time`) | `latencyMs` | test `time` |

Missing values stay unknown and are never counted as zero; each metric reports
how many attempts recorded it. When input and cache-read tokens are both
recorded, `usage.cache_read_share` gives the share of input tokens read from the
prompt cache, a main cost driver. The Markdown and HTML reports add a "Cost and
usage" section when cost or tokens were recorded.

`--max-cost-ratio R` adds a gate: current mean usage per attempt must be at most
`R` times the baseline (`1.0` = no increase, `0.5` = at least halve it). The
quality gate still applies, so a cheaper run that loses a check fails.
`--cost-metric auto` (the default) uses recorded cost, else total tokens;
`cost`, `tokens` and `duration` select one explicitly. If the chosen metric is
missing on any matched attempt, or the baseline mean is zero, the comparison
exits 2 rather than guessing.

```bash
evalarc diff baseline.json current.json --max-cost-ratio 0.5
```

```text
Cost gate (cost_usd): current/baseline 0.412, limit 0.5 — pass
```

EvalArc does not price tokens. Token counts from different models use different
tokenizers and prices, so prefer recorded cost when the model changes. A JUnit
duration times the test, which may not include the agent. Ratios come from one
run each and carry no interval; repeat runs when the margin is small.

### Turns and tool calls

Quality can stay the same while an agent takes twice the turns. For Inspect
logs, `--transcript-metrics` counts each attempt's recorded messages and adds
`n_turns` (generated assistant messages; few-shot messages from the sample
input are skipped), `n_tool_calls`, `n_messages` and
`n_error_retries` to `usage`, and `--cost-metric turns` or `tool_calls` gates
on them:

```bash
evalarc diff baseline.json current.json --transcript-metrics \
  --max-cost-ratio 1.2 --cost-metric turns
```

promptfoo and JUnit record no transcripts, so these metrics stay unknown and a
turn or tool-call gate exits 2. Without the flag, `usage` and every report are
unchanged; folders written with it record `transcript_metrics` and need 0.21.0
or later to verify. Time to first token and output tokens per second are not
reported: the supported exports carry no streaming timestamps.

## How each format maps to checks

| Format | Case | Check | Passed when |
| --- | --- | --- | --- |
| Inspect AI log | sample `id` | each scorer (dictionary values become `scorer/key`) | `C`, `true`, or a number ≥ `--threshold` (default 1.0) |
| promptfoo JSON | test description (plus vars when descriptions repeat; provider and prompt index when a run has several) | each assertion (`metric` name, or type and value) | the assertion's `pass` |
| JUnit XML | `classname::name` | `passed` | no `failure`, `error` or `skipped` element |

`I`, `N` and `P` (partial) Inspect scores count as not passed. Errors and
skips are unassessed, not failures. Inspect's `.eval` archives use zstd, which
Python reads from 3.14. On earlier versions, run Inspect with
`--log-format json` or convert with `inspect log dump LOG.eval > LOG.json`.

## pytest and Node JUnit files: measured behaviour

Measured with files written by pytest 8.4.2 (`junit_family` `xunit1` and
`xunit2`), pytest-xdist 3.9.0, pytest-rerunfailures 16.7 and Node 22.23.3
`node --test --test-reporter=junit`. Other versions may write different XML.

**pytest.** `xunit1`, `xunit2` and `-n 3` gave the same case IDs and the same
changes. `classname` comes from the file path, so equal test names in two files
stay separate.

| In the run | How `diff` reads it |
| --- | --- |
| Setup, teardown or collection error | `<error>`: unassessed. In both runs with nothing else assessed, it blocks |
| pytest-xdist worker crash | `<error>` on the test that was running |
| `skip`, `xfail` | unassessed. A skip or xfail in both runs does not block |
| Skipped in the baseline, failing now | counted as `unchanged`; it does not block, because it never passed |
| Non-strict `xpass` | a plain pass: nothing in the file marks it |
| Strict `xpass` | failed |
| Parametrized ids | kept as written (`test_p[a b]`, `test_p[\xe9]`). An object parameter gets a positional id (`test_p[x3]`), so reordering parameters changes what it pairs with |
| A test that errors and is new in the current run | `added`, which never blocks. This includes a new module that fails to import |

**pytest-rerunfailures: the file loses the failed attempts.** Each rerun
attempt is written as a `<testcase>` with no `failure` element, so it reads as a
pass. A test that failed once and then passed reads 2/2. A test that failed all
three attempts reads 2/3, so against a baseline that failed once without reruns
it is reported as `improved`. EvalArc cannot recover this from the XML. Produce
the gated JUnit file without `--reruns` or `flaky` markers.

**Node: files and suites are not part of the ID.** Every testcase has
`classname="test"` and no file attribute, so tests with the same name in
different files or `describe` blocks count as attempts of one check. If one
starts failing while its namesake starts passing, the count does not change and
the gate passes. Use test names that are unique across the whole run. A failing
`todo` test carries a `failure` element and reads as failed.

## Use the GitHub Action

The action installs EvalArc from its own revision into a virtual environment,
runs the diff, appends the summary to the job summary and exposes
`gate-passed`, `blocking-changes` and `report` outputs. It runs on Linux and
macOS runners with Python 3.11+.

```yaml
- uses: noteflowai/evalarc@v0.14.0 # or a full commit SHA
  with:
    baseline: evals/baseline.json
    current: results/current.json
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: evalarc-diff
    path: evalarc-diff/
```

Inputs: `baseline`, `current` (required), `format` (`auto`), `threshold`
(`1.0`), `output` (`evalarc-diff`, must not exist yet) and
`fail-on-regression` (`true`; set `false` to report without failing). Unusable
input always fails the step. Optional `held-out` (split file), `harness`
(space-separated paths) and `require-generalization` (`false`) add the
[held-out review](#held-out-split-did-the-change-generalize) and
[leakage scan](#harness-leakage-scan); their results are exposed as the
`generalization-state` and `leakage-hits` outputs and as warning annotations on
the leaking file and line. `max-cost-ratio`, `cost-metric` and
`transcript-metrics` (`false`) add the
[cost gate](#cost-at-equal-quality); its ratio is the `cost-ratio` output.
`cases` and `require-regression-suite` (`false`) add the
[suite view and gate](#capability-and-regression-suites); the count of
regression cases that did not succeed on every trial is the
`regression-failures` output, with a warning annotation for each of the first
10 cases.

Case IDs and check names printed to the log come from the result files. The
action pauses workflow-command processing while `evalarc diff` runs. If you call
the CLI directly in a `run:` step on results you do not fully trust, do the
same:

```bash
token="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
echo "::stop-commands::$token"
evalarc diff baseline.json current.json --output evalarc-diff || code=$?
echo "::$token::"
exit "${code:-0}"
```

```yaml
- uses: noteflowai/evalarc@v0.16.0
  with:
    baseline: evals/baseline.json
    current: results/current.json
    held-out: evals/split.json
    harness: prompts/ skills/ tools.json
    require-generalization: "true"
```

To review every step of a tuning loop rather than one change, use
[`evalarc hillclimb-review`](hillclimb-review.md). Before tuning against an
evaluation, run [`evalarc eval-health`](eval-health.md)
on its results to find saturation, never-passing checks, flaky checks and
pipeline errors.

### Where the baseline comes from

**Committed baseline.** Keep an accepted result file in the repository
(for example `evals/baseline.json`) and update it in a reviewed commit when a
change is intended. This is the simplest option and makes baseline updates
visible in code review.

**Base-branch run.** Evaluate the pull request's base commit in the same job,
then the head commit. Use this when results depend on the code under review and
the evaluation is cheap and deterministic enough to run twice:

```yaml
name: Evaluation regressions
on: pull_request
permissions:
  contents: read
jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.base.sha }}
          path: base
      - uses: actions/checkout@v4
        with:
          path: head
      - uses: actions/setup-node@v4
        with:
          node-version: "22"
      - name: Evaluate both revisions with the same configuration
        run: |
          (cd base && npx promptfoo@0.123.1 eval --no-cache -o ../baseline.json) || true
          (cd head && npx promptfoo@0.123.1 eval --no-cache -o ../current.json) || true
      - uses: noteflowai/evalarc@v0.14.0
        with:
          baseline: baseline.json
          current: current.json
```

promptfoo exits nonzero when a test fails, hence `|| true`; the diff still exits
2 if a result file was not written. For repeated model calls, record several
attempts (Inspect `--epochs`, promptfoo `--repeat`) so `less_reliable` separates
flaky checks from consistent failures.

### Comment on the pull request

The job summary needs no extra permissions. To also post `summary.md` as a
comment, grant `pull-requests: write` and add:

```yaml
- if: always() && github.event.pull_request.head.repo.full_name == github.repository
  env:
    GH_TOKEN: ${{ github.token }}
    PR: ${{ github.event.pull_request.number }}
  run: gh pr comment "$PR" --body-file evalarc-diff/summary.md --edit-last --create-if-none
```

Pull requests from forks receive a read-only token, so the condition skips them.

## Limits

The comparison trusts each tool's recorded pass/fail decisions and scores; it
does not regrade outputs or authenticate the files. Matching is by recorded
identifiers: renaming a promptfoo test description or Inspect sample ID appears
as one removed and one added check. Numeric scores below full credit count as
not passed unless you lower `--threshold`; a fall from 0.9 to 0.6 at the default
threshold is not reported. Use the [EvalArc audit workflow](workflow.md) when
you also need to check the grader itself.

In `summary.md`, the run status, the headline metric name and the case and check
identifiers in the change table are escaped (pipes as `\|`, backticks as
apostrophes, line breaks including carriage returns as spaces), so a crafted
value cannot add a heading or a passing verdict; `diff.json` keeps them
unmodified. The same rule covers the harness-leakage table (file, case and
matched text), and the `eval-health` and `judge-score` Markdown summaries (file,
case, check and judge model names, and values embedded in finding text, in code
spans, which GitHub does not autolink; the rest of the finding text on one line
with Markdown and HTML punctuation backslash-escaped). HTML reports escape every
value. Escaping protects the rendered summary and does not validate or change the
recorded evidence. Because `eval-health` builds its finding text once, the
human-readable `message`/`detail` strings in `health.json` carry the same code
spans; the structured fields they quote keep the raw values.
