# Malformed Inspect scores in evalarc diff

`evalarc diff` reads Inspect logs as `.json` files or `.eval` archives. Each sample's `scores` field must be a JSON object that maps scorer names to scores. Here is an example:

```json
"scores": {"match": {"value": "C"}, "includes": {"value": "C"}}
```

## What happens with a malformed value

Sometimes a log is hand-merged, edited or corrupted, and one sample ends up with a `scores` value that is not an object. That value can be a non-empty list, a non-empty string, a non-zero number or `true`. When EvalArc finds such a value, it rejects the whole log. It does not skip the sample, because a skipped sample would make its checks look removed or improved. The output below is illustrative. The sample id and position in your message come from your log.

```text
$ evalarc diff baseline.json current.json --output review
Inspect log sample 'refund-small' at position 0 has scores of type array: expected an object mapping scorer names to scores. A sample whose scores cannot be read would hide its checks from the comparison. Re-export the log from Inspect (inspect log dump) instead of editing it.
$ echo $?
2
```

The message names these things:

- the sample id, in the same form EvalArc uses in other loader errors (Python repr, so a string id appears in single quotes and ids longer than 80 characters are shortened)
- the sample's position in the log's sample list
- the JSON type it received: `array`, `string`, `number` or `boolean`

The command exits with code 2, the same code it uses for other unusable inputs such as a log with no samples. No report folder is written, because loading fails before the comparison runs. The rule is the same for an errored sample, because EvalArc reads its scores whenever the field is non-empty.

In CI, treat exit code 2 as "input unusable". Exit code 1 means the gate found blocking changes, and exit code 0 means the gate passed.

## How to recover

1. Find the sample by the id and position in the message.
2. Export the log again from Inspect, for example with `inspect log dump`, rather than fixing the field by hand.
3. Run `evalarc diff` again.

## What still loads as before

- An object value is read exactly as before.
- A missing `scores` key, `null`, or any empty or false value (`{}`, `[]`, `""`, `0`, `false`) still counts as no scores. An errored sample without scores still records the `sample error` check.

EvalArc does not validate the individual score entries inside a valid `scores` object. promptfoo and JUnit inputs are unaffected.

## Malformed eval.config

EvalArc reads the run's epoch setting from an Inspect log's `eval.config` field and records it in the run identity. When the field holds a value, that value must be a JSON object, for example:

```json
"config": {"epochs": 2}
```

If `eval.config` is a non-empty list, a non-empty string, a non-zero number or `true`, EvalArc rejects the whole log instead of failing with an internal error. The same rule applies to `.eval` archives, where `eval` comes from `header.json`. The output below is illustrative. `broken-current.json` is a copy of the example log with `eval.config` set to `["x"]`.

```text
$ evalarc diff examples/results-diff/inspect/baseline.json broken-current.json
Inspect log field eval.config must be an object (got array): the run's epoch setting cannot be read. Re-export the log from Inspect (inspect log dump) instead of editing it.
$ echo $?
2
```

The message gives the JSON type it received: `array`, `string`, `number` or `boolean`. The command exits with code 2, the same code it uses for other unusable inputs. Loading fails before any comparison is produced, so the gate cannot pass on a log whose run identity cannot be read.

EvalArc checks samples, sample scores and the headline before `eval.config`. A log with several defects therefore reports the same first error as before this check existed.

### How to recover

1. Open the log named in the command and look at `eval.config`.
2. Export the log again from Inspect, for example with `inspect log dump`, rather than fixing the field by hand.
3. Run `evalarc diff` again.

### What still loads as before

- An object value is read exactly as before. EvalArc does not validate the keys inside it or the `epochs` value.
- A missing `config` key, `null`, or any empty or false value (`{}`, `[]`, `""`, `0`, `false`) still counts as no config. The run identity then records no epoch setting.
- Logs that loaded before load with identical output.

## Malformed results.scores metrics

EvalArc reads the headline score from the `metrics` object of a group in the Inspect log's `results.scores` list, for example:

```json
"scores": [{"name": "match", "metrics": {"accuracy": {"value": 0.8125}}}]
```

If a group's `metrics` holds a value that is not an object and EvalArc cannot read the headline from it, EvalArc rejects the whole log with a named error. Before, it failed with raw Python text or a traceback. The same rule applies to `.eval` archives, where `results` comes from `header.json`. The output below is illustrative. `broken-current.json` is a copy of the example log with `results.headline` removed and `results.scores[0].metrics` set to `["accuracy"]`.

```text
$ evalarc diff examples/results-diff/inspect/baseline.json broken-current.json --output review
evalarc: Inspect log field results.scores[0].metrics must be an object (got array): the headline score cannot be read. Re-export the log from Inspect (inspect log dump) instead of editing it.
$ echo $?
2
```

The message gives the group's position and the JSON type it received: `array`, `string`, `number` or `boolean`. The command exits with code 2, and no report folder is written, because loading fails before the report is produced.

EvalArc checks samples, sample scores, `results`, `results.scores`, each group and `results.headline` before this check, and `eval.config` after it. A log with several defects therefore reports the same first error as before this check existed.

### How to recover

1. Open the log and look at the `metrics` of the group at the position in the message.
2. Export the log again from Inspect, for example with `inspect log dump`, rather than fixing the field by hand.
3. Run `evalarc diff` again.

### What still loads as before

- An object value is read exactly as before.
- A missing `metrics` key, `null`, or any empty or false value (`{}`, `[]`, `""`, `0`, `false`) still counts as no metrics.
- A non-object value that loaded before without an error still loads the same way. For example, an array that does not contain the wanted metric gives no headline from that group, and `[1, {"value": 0.5}]` with no headline marker still gives the value 0.5.
- EvalArc does not validate keys or values inside a valid `metrics` object beyond the existing checks.

## Malformed promptfoo testCase.options

EvalArc reads the grader provider from `results.results[i].testCase.options` in a promptfoo export, for example:

```json
"testCase": {"description": "duplicate refund is rejected", "options": {"provider": "openai:gpt-4o-mini"}}
```

If `options` is a non-empty string, a non-zero number, `true` or a non-empty array, EvalArc rejects the whole export with a named error. Before this check it failed with a Python `AttributeError`. The output below is illustrative. `broken-current.json` is a copy of the example export with `"options": "x"` in the first row's `testCase`.

```text
$ evalarc diff examples/results-diff/promptfoo/baseline.json broken-current.json --output review
promptfoo output field results.results[0].testCase.options must be an object (got string) (test 'duplicate refund is rejected'): the result row cannot be read. Re-export with promptfoo eval --output instead of editing results.
$ echo $?
2
```

The message gives the row's zero-based position in `results.results`, the JSON type it received (`string`, `number`, `boolean` or `array`) and the test label. It never prints the `options` value. The command exits with code 2, and no report folder is written.

EvalArc checks rows, `testCase`, `vars`, `gradingResult`, component results, `promptIdx` and duplicate rows before this check. An export with several defects therefore reports the same first error as before this check existed.

### How to recover

1. Find the row by the position and test label in the message.
2. Export the results again with `promptfoo eval --output` rather than fixing the field by hand.
3. Run `evalarc diff` again.

### What still loads as before

- An object value is read exactly as before. Its `provider` is recorded in `graders.grader_models`, and EvalArc does not validate other keys inside it.
- A missing `options` key, `null`, or any empty or false value (`{}`, `[]`, `""`, `0`, `false`) still counts as no options.
- Exports that loaded before load with identical output. Inspect and JUnit inputs are unaffected.
