<p align="center"><img src="docs/assets/banner.svg" alt="EvalArc — Higher score. New failure." width="960"></p>

<p align="center"><strong>Find the agent regression behind a better score.</strong><br>
Review changed checks, follow the recorded actions, and hand off evidence someone else can verify.</p>

<p align="center">
  <a href="https://noteflowai.github.io/evalarc/#regression"><strong>Try the recorded failure →</strong></a> ·
  <a href="docs/first-review.md">First local review</a> ·
  <a href="https://huggingface.co/spaces/glayguo/evalarc">Hugging Face</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/noteflowai/evalarc/actions/workflows/ci.yml"><img src="https://github.com/noteflowai/evalarc/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/noteflowai/evalarc/releases/latest"><img src="https://img.shields.io/github/v/release/noteflowai/evalarc" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="Python 3.11+">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/noteflowai/evalarc" alt="MIT license"></a>
</p>

**90% → 93.75%. Two checks improve. One previously passing check fails.**
A tool commits a note but returns an error. Retrying with a new key writes the
note again. EvalArc exposes that regression instead of letting the higher
average score settle the review.

<a href="https://noteflowai.github.io/evalarc/#regression"><picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/first-review.png">
  <img src="docs/assets/first-review.gif" alt="Recorded walkthrough: the score rises, a retry duplicates a note, and the strict acceptance gate rejects the policy." width="960">
</picture></a>

EvalArc is a Python command-line reviewer for agent evaluations. It compares
saved runs check by check, applies explicit acceptance gates, and writes reports
that someone else can recompute from the original records.

The demonstration replays saved Docker runs of scripted controls. No installation,
account or model key is needed to explore it. **Research preview** · MIT ·
Python 3.11+ · Linux for local workflows · no third-party Python runtime dependencies.

The [homepage](https://noteflowai.github.io/evalarc/) compares the recorded model upgrade before you enter the full lab. Switch generation seeds, open that exact output, or save a result image with the comparison scope. The full model review keeps the selected case and seed in its URL.

Product direction and acceptance milestones: [Roadmap](ROADMAP.md). How the
recommendations of Anthropic's *Demystifying evals for AI agents* map to EvalArc,
and what it does not cover: [Agent evaluations, mapped](docs/agent-evals.md).

## Review a real model upgrade

[Compare Qwen3-8B and Qwen3.8-27B-FP8](https://noteflowai.github.io/evalarc/model-upgrade/):
8 public support-planning cases, 3 fresh generations per configuration, all 48
original answers and native pytest checks. Download the comparison or regrade it
offline. Plans are not executed; model size and quantization differ.
Complete plans improve **15/24 → 19/24**, while **10 named checks lose passes**
and the upgrade gate fails. These checks share two format/schema failures.
[Protocol and reproduction](examples/model-upgrade/README.md).

**[First review, no clone required](docs/first-model-review.md)** — Install the released CLI, download the fixed records, and reproduce the failed model-upgrade gate.

<a href="docs/first-model-review.md"><picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/ai-first-review.png">
  <img src="docs/assets/ai-first-review.gif" width="960" alt="Install the released CLI, download the fixed records, and reproduce the failed model-upgrade gate.">
</picture></a>

## Start with one review

1. **See the regression.** [Compare the two revisions](https://noteflowai.github.io/evalarc/#regression),
   then inspect `retry-after-commit` in the [case explorer](https://noteflowai.github.io/evalarc/#explorer).
2. **Check the decision.** [Compare the acceptance gates](https://noteflowai.github.io/evalarc/#suite):
   the same 93.75% score passes a permissive rule and fails the strict notes rule.
3. **Recompute it locally.** The [first-review walkthrough](docs/first-review.md)
   installs the published wheel, downloads the records and rebuilds the comparison.
   Verification exits 0 for consistency; comparison exits 1 for the regression.

Install the released reviewer from [PyPI](https://pypi.org/project/evalarc/0.23.15/)
in a fresh virtual environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install evalarc==0.23.15
evalarc --version
```

PyPI and GitHub Releases provide the same wheel and source archive.
[Checksum-pinned installation](docs/publication.md#python-distributions) is also available.
The offline review needs no Docker, Node, GPU or model API. Follow the
[download and comparison commands](docs/first-review.md#3-recompute-the-recorded-regression)
to produce your first HTML report without cloning the source.

## Bring your own work

| What you need to review | Use EvalArc to | Start here |
| --- | --- | --- |
| A changed agent implementation | Compare matching evaluations and inspect regressed checks | [Run and compare](docs/workflow.md) |
| Inspect AI, promptfoo or JUnit results before and after a change | List the checks that lost passes, even when the headline improves; fail the pull request | [CI gate and GitHub Action](docs/ci-gate.md) |
| A prompt or skill change tuned against part of an eval | Compare held-out and tuning cases for an overfitting signal; find case text copied into prompts | [Held-out split](docs/ci-gate.md#held-out-split-did-the-change-generalize) |
| A cheaper model, lower thinking effort or shorter prompt | Require no lost checks and recorded cost or tokens at most a set ratio of the baseline | [Cost at equal quality](docs/ci-gate.md#cost-at-equal-quality) |
| Saved results you plan to tune against | Find saturation, never-passing and flaky checks, inconsistent grading, truncation, self-grading, pipeline errors and noise above the change you need; report case-level pass@k and pass^k and check capability/regression suite roles | [Eval health](docs/eval-health.md) |
| A grader you are about to trust, or a change judged by preference | Blind spot checks with false accepts/rejects; blind randomized A/B against the baseline with position-bias checks; agreement and consensus across several annotators | [Blind judging](docs/judging.md) |
| A folder of reports from many runs | Open one local index with every report's verdict; sort, filter and drill in | [Browse reports](docs/viewer.md) |
| A new evaluation for your application | Scaffold cases, a programmatic grader, a runner and a hillclimb config; review the inputs before any run | [Evaluation project](docs/eval-init.md) |
| A prompt or skill you want to hillclimb with your own model-calling commands | Run the loop: tuning failures only, edits limited to allowed files, pasted-case and leakage rollback, keep/rollback by held-out results | [Hillclimb run](docs/hillclimb-run.md) |
| Results of each step of a hillclimbing loop | Replay keep/rollback rules on tuning and held-out cases, triage stalls, and decide whether to merge | [Hillclimb review](docs/hillclimb-review.md) |
| A Strands Evals task with observed state | Recheck notes and closure using native SDK reports and case/rule identities | [Interactive review](https://noteflowai.github.io/evalarc/strands/index.html) · [Run the example](examples/strands-state-review/README.md) |
| Saved AgentCore Evaluate results and spans | Inspect valid zero scores, skipped judgments, missing results and skill delivery | [Export-to-review walkthrough](docs/agentcore-first-review.md) |
| Repeated judgments on one fixed recording | Separate score variation, verdict disagreement and incomplete assessments | [Judge Stability](docs/judge-stability.md) |
| Labelled choice decisions with reported probabilities | Choose an abstention threshold on calibration records, then check held-out error, coverage and invalid responses | [Decision Coverage](docs/decision-coverage.md) |
| A report received from another developer | Recompute summaries, configured gates and JUnit from original inputs | [Offline verification](docs/verification.md) |
| A correct file with questionable execution | Inspect temporary writes, file access and actual service submissions | [Runtime behavior review](https://noteflowai.github.io/evalarc/behavior-audit/index.html) · [Local review without cloning](docs/behavior-first-review.md) |
| A grader or candidate you want to execute | Run a reference and deliberate faults against a task contract | [Run an audit](#run-an-audit) |

Trace import accepts a [bounded export format](docs/trace-workbench.md), not arbitrary
cloud exports. Its scored controls are synthetic; the separate MCP example records
actual local delivery with no evaluator scores. No live AgentCore evaluation is claimed.

Trying your own records? [Tell us where the first review helped or got stuck](https://github.com/noteflowai/evalarc/issues/new?template=first-use.yml).
A minimal redacted example is enough; a failed setup is useful feedback too.

### Gate a pull request on the results you already have

`evalarc diff` pairs every case and check in two Inspect AI logs, promptfoo
`--output` files or JUnit XML reports. It exits 1 when a check that passed on
the baseline fails, passes less often, is skipped or disappears, and writes an
offline report with copies of both inputs. In the
[recorded Inspect example](examples/results-diff/README.md), accuracy rises from
0.625 to 0.8125 while three checks lose passes. An unfinished baseline or current
run (an Inspect log whose status is not `success`) also fails the gate with exit 1,
because checks missing from it cannot be compared; rerun that evaluation to
completion and compare again. A case that only errored, in both runs, fails the
gate too, since nothing was measured for it.

Inspect writes `.eval` logs by default. Before Python 3.14, convert them first:
`inspect log dump LOG.eval > LOG.json`, or run Inspect with `--log-format json`.

A promptfoo file whose `gradingResult.componentResults` is not an array, holds
an entry that is not an object, or has an entry `assertion` that is not an object
stops loading with exit 2 and an error naming the field path, the JSON type found
and the test, for example `results.results[0].gradingResult.componentResults[1]
must be an object (got string)`. This applies to provider-error rows too.
Re-export with `promptfoo eval --output` instead of editing the file.

A result row whose `provider` is a list, a number or a boolean also stops
loading before any comparison. The error names the field path, the JSON type
found and the test, for example `promptfoo output field
results.results[0].provider must be a string or an object (got array) (test
'<label>'): the result row cannot be read`. Earlier versions crashed here with
an `AttributeError` traceback. A string provider such as `"echo"` and an object
provider (named by its `label`, then its `id`) load as before. A missing,
`null` or empty provider is still reported as `provider`.

The same exit 2 applies when `results.stats` is present but is not an object,
or when its `successes`, `failures` or `errors` count is not a non-negative
integer (a string, boolean, negative number, fraction or object). Loading stops
before any report is written, and the error names the field and the JSON type
found, for example `promptfoo output field results.stats.successes must be a
non-negative integer (got string): the pass-rate headline cannot be read`.
A missing, `null` or empty `stats` still loads with no pass-rate headline. A
missing or `null` count counts as 0. Other `stats` keys, such as `tokenUsage`,
are not read.

```yaml
- uses: noteflowai/evalarc@v0.23.15 # or a full commit SHA
  with:
    baseline: evals/baseline.json
    current: results/current.json
```

See [the CI gate guide](docs/ci-gate.md) for format mapping, baseline patterns and
pull request comments.

## What the recorded evidence covers

| Task | Interaction | Declared faults | Detected by only one case |
| --- | --- | ---: | ---: |
| `durable-kv` | Coding artifact: responses, transactions and restart durability | 8 | 3 |
| `support-routing` | Simulated ticket tools: routing, exact notes, closure and unrelated state | 7 | 2 |
| `robot-evidence-review` | Attributed recordings: coordinates, clocks and missing observations | 6 | 1 |

The saved audits detect **21/21 declared faults across three task packs**. Six
faults depend on one detecting case each. Removing a sole detector lowers a fresh
audit's mutation score; these margins expose that dependency before the change.
They do not establish coverage of unseen faults.
[Inspect coverage](https://noteflowai.github.io/evalarc/#coverage) ·
[Methodology](docs/methodology.md) · [251 audit case records](docs/casebook.md).

For deeper exploration: [repeated attempts](docs/reliability.md),
[TOML suites and CI](docs/suites.md), [Python/JavaScript candidates](docs/languages.md),
[recorded GPU research pilots](docs/research-pilots.md),
[architecture](docs/architecture.md) and [papers](docs/research.zh-CN.md).

**Review independent-source task outcomes.**
[The SWE workflow review](https://noteflowai.github.io/evalarc/independent-swe/index.html)
retains 36 GPU attempts on three public source tasks across four fixed conditions.
31 have assessable native reports; five remain uncertain because of upstream
infrastructure flags. None obtained acceptance. Inspect the actual MCP preloads,
eight nonempty patches, tool failures and six upstream controls.
[Methods and offline records](examples/independent-swe/README.md).

**Does “finished” mean the task passed?**
[Equal-length context controls](https://noteflowai.github.io/evalarc/context-controls/index.html)
retain twelve Qwen3-8B attempts in two separate cohorts. Relevant guidance and
unrelated prose each use a 476-token MCP payload. Inspect protocol timeouts,
unchanged starter programs, numerical errors and every independent case check.
Each cohort resolves 0 of 6 tasks; the diagnostic follow-up is a public development
experiment, not a held-out efficacy result. [Methods and offline verification](examples/context-controls/README.md).

**Continue from a reviewed session, then check the delivered work.**
[Funes MCP handoff](https://noteflowai.github.io/evalarc/funes-handoff/index.html)
records six Qwen3-4B continuations of one public Qwen3-8B program.
The memory condition retrieves through the actual MCP entrypoint; all six
programs remain unchanged and score 87.5%, with no task fully resolved.
Inspect the source passages, commands and independent coordinate checks.
[Use the source example](https://github.com/noteflowai/dsh-skills-anywhere/tree/main/examples/funes-handoff)
· [Methods and offline evidence](examples/funes-handoff/README.md).

**Carry the reviewed skill into the next session.**
[Pinned skill handoff](https://noteflowai.github.io/evalarc/skill-handoff/index.html)
follows an earlier MCP skill load into six new continuations. Both conditions
receive the exact historical skill through workflow-selected MCP; one also
offers Funes retrieval. Six preloads and six historical retrieval results
succeed, but every program remains unchanged and full acceptance is 0/6.
[Methods and complete evidence](examples/skill-handoff/README.md).
This uses a different prior session from the no-skill handoff above.

**Does a correct answer file prove the delivered program works?**
[Three native Harbor controls](https://noteflowai.github.io/evalarc/harbor-controls/index.html)
separate answer reward from independently executed code. One control receives
100% answer reward but its program scores 80% and fails strict acceptance.
These are declared scripted controls, with raw ATIF and an offline evidence
bundle; no model inference or unseen-exploit claim.
Feature history lives in the [changelog](CHANGELOG.md).

## Run an audit

To execute the built-in Python reference and eight deliberate coding faults,
install the wheel above, then use Docker:

```bash
docker pull python:3.12-slim
evalarc audit --seeds 17 41 97 --output runs/audit
```

Open `runs/audit/index.html`. Exit 0 means the reference passed and all declared
faults were detected in their intended dimensions; 1 means an audit/candidate
failed, and 2 means invalid input or an environment failure.

For the bundled trusted controls, this shorter CPU-only run uses the host:

```bash
evalarc audit --task support-routing --backend local --trust-local --output runs/support-audit
```

Local execution has your user privileges. Use Docker for candidate isolation;
see [execution boundaries](SECURITY.md) and [readiness checks](docs/workflow.md).
Use a fresh output path for another run. To develop EvalArc itself, see
[Development](#development).

## Coding task

| Dimension | Weight | Representative evidence |
| --- | ---: | --- |
| Basic behavior | 25% | Overwrite, deletion, JSON values, seeded state machine |
| Validation | 15% | Reject bad inputs without mutating state or terminating |
| Transactions | 20% | Commit complete batches; roll back invalid batches |
| Compare-and-swap | 15% | Match, mismatch, absent keys, Boolean/number distinction |
| Persistence | 15% | State survives clean process restarts |
| Crash recovery | 10% | Acknowledged writes survive SIGKILL and restart |

There are **15 cases per seed**. Scores average cases within a dimension, then
apply the weights above. Full resolution requires every case to pass.
The eight controls cover false acknowledgements, memory-only storage, partial
batches, unconditional CAS, weak JSON equality, ignored deletes, invalid keys,
and commits deferred until exit.

In the bundled Docker audit, the Boolean/number equality defect earns a
**0.925 partial score** but fails full resolution. The report identifies the
specific CAS check that detects it. Partial progress and acceptance are separate.

The grader computes expectations outside the candidate container; it never
accepts a candidate's claimed reward. The SQLite reference and the in-memory
oracle use different implementations. Each report records the candidate, grader,
and case fingerprints, runtime limits, seeds, and resolved container image ID.

## Evaluate a coding agent's output

```bash
evalarc init workspace/durable-kv
# Give this workspace and its TASK.md to your coding agent.

# After it edits main.py:
evalarc evaluate workspace/durable-kv --seeds 17 41 97 --output runs/candidate
```

For the coding pack, the CLI evaluates completed artifacts; it does not record
the process that produced them. Use `evalarc init --reference workspace/reference`
to create the positive control. Custom entrypoints are described in the
[candidate command guide](docs/candidate-commands.md).

## Tool-using agents

```bash
evalarc tasks
evalarc init workspace/support --task support-routing --reference
evalarc evaluate workspace/support --task support-routing --output runs/support
```

Replace the scripted reference with a policy that speaks the
[support JSONL protocol](src/evalarc/assets/SUPPORT_TASK.md). The evaluator sends
observations; the candidate requests tool operations or finishes. Only the
host's resulting ticket state determines business scores. Claimed success has
no scoring authority. A case is resolved only when every check passes.

In the [recorded support audit](examples/support-audit/index.html), retrying a
committed note with a new idempotency key earns **0.9375** but fails acceptance
because it duplicates the note. The trace shows the error, retry, and state changes.

An [independent JavaScript policy](examples/support-node/README.md) demonstrates
a non-Python entrypoint:

```bash
evalarc evaluate examples/support-node --task support-routing \
  --backend local --trust-local --output runs/support-node
```

This command requires Node.js. The Python core has no third-party runtime
dependencies. EvalArc does not call an LLM or provision model credentials.

## Checkpoint analysis

For progress over time, save checkpoint evaluation JSON together with elapsed
seconds measured by your experiment harness:

```bash
evalarc trajectory checkpoints.json --budget-seconds 3600 --output runs/trajectory.json
```

The [checkpoint format and scoring rules](docs/methodology.md#checkpoint-analysis)
include regression handling and comparability checks. Missing agent tokens and
costs remain `null`. Caller-reported elapsed time is not a METR time horizon.

## Project scope

**EvalArc audits graders and reviews evaluation evidence for coding and
tool-using agents.** Executable tasks, outcome checks outside the candidate,
revision comparisons and portable reports help developers assess whether
results meet acceptance requirements and grading rules detect declared defects.

The project serves as an audit layer within existing evaluation environments
and experiment workflows. It focuses on three questions: does the result meet
the task contract, did a change introduce a regression, and can the conclusion
be checked against the original records? See the
[architecture](docs/architecture.md) and [methodology](docs/methodology.md)
for task contracts, scoring rules and integration scope.

Native Harbor task export, oracle/NOP execution and ATIF 1.8 records are
available as [bounded research integrations](docs/research-pilots.md).
A general production adapter, Prime Intellect integration and calibrated
long-horizon task sets remain future work.

## Research basis

Software-engineering agent evaluation, executable training environments and
verifier reliability inform the design. The [research report](docs/research.zh-CN.md)
explains the technical motivation and engineering references; the
[paper catalog](research/papers.json) records paper sources, versions and
publication status as of the documented search.

## Scope and evidence

The public records validate graders and the review workflow. Tasks, reference
implementations, fault controls and random seeds are public. Detection results
apply to the declared defects, selected cases and recorded execution conditions.
Changing seeds alone does not create an independent held-out evaluation or
establish that the data was excluded from training.

The [coding audit](examples/audit/index.html),
[support audit](examples/support-audit/index.html) and
[validation record](docs/validation.md) provide inspectable implementation evidence.
Coverage of unknown defects, resistance to reward hacking, model capability
rankings and training transfer require separate evaluation with independent
data and an appropriate experimental design.

## Development

Clone the source for development and for the `examples/` commands in this README:

```bash
git clone https://github.com/noteflowai/evalarc.git
cd evalarc
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q
ruff check .
ruff format --check .
python -m build
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md),
[migration notes](docs/migration.md), and [LICENSE](LICENSE).
The [task-author guide](docs/task-authoring.md) explains
the current built-in extension points. CI includes Python checks, the Node
policies, and Docker audits for all three task packs.

## Recorded lockfiles: for reproduction only

The lockfiles in these folders record the environment of saved runs, and their hashes are part of that record.
They contain packages with known security advisories. Use them only to reproduce a saved run in an isolated
environment, never in production. The `evalarc` package itself has no runtime dependencies.

- `examples/behavior-audit/pilot/harness/provider/`
- `examples/context-controls/initial/dependencies/`
- `examples/context-controls/protocol/dependencies/`
- `examples/funes-handoff/dependencies/`
- `examples/skill-handoff/dependencies/`
- `examples/skill-handoff/frozen/provider/`
