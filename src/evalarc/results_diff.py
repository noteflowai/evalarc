"""Compare two saved result files from other evaluation tools, check by check.

Supported inputs are Inspect AI logs (JSON, or ``.eval`` when this Python can
decompress it), promptfoo ``--output`` JSON and JUnit XML. Each input is reduced
to cases, named checks and repeated attempts. The comparison then reports every
check whose pass count fell, even when the tool's headline metric improved.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from evalarc.usage import compare_usage, inspect_usage, junit_usage, promptfoo_usage

SCHEMA = "evalarc.results-diff.v1"
FORMATS = ("auto", "inspect", "promptfoo", "junit")
MAX_INPUT_BYTES = 512 * 1024 * 1024
# Kinds that fail the gate, in the order they are reported.
BLOCKING = ("regressed", "less_reliable", "unassessed", "less_covered", "removed")
# The checks the loaders write for a case that produced an error instead of a result.
ERROR_CHECKS = ("sample error", "provider error")
KINDS = (*BLOCKING, "improved", "added")
INTERPRETATION = (
    "Compares recorded check outcomes only. A check counts as passed when the source tool "
    "marked it passed or its numeric score met the threshold. No regression does not mean "
    "the task is resolved, and the tool's own grading is not re-executed or authenticated."
)
SAMPLING_NOISE_NOTE = (
    "A change is marked within sampling noise when the baseline and current pass proportions "
    "have overlapping 95% Wilson intervals, so the recorded number of attempts cannot separate "
    "it from repeat-sampling variation. This is a descriptive flag, not a significance test, and "
    "it never relaxes the gate. To resolve a flagged change, record more attempts per check."
)
# Standard-normal quantile for a two-sided 95% interval, used only for the Wilson bound.
_WILSON_Z = 1.959963984540054


def load_results(
    path: Path, fmt: str = "auto", threshold: float = 1.0, keep_messages: bool = False
) -> dict:
    """Read one result file into cases -> checks -> attempts.

    ``keep_messages`` keeps each Inspect sample's message list on its attempt metadata
    (for judge-packet --include-transcript); otherwise only small counts are kept.
    """
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}; choose one of {', '.join(FORMATS)}")
    if not math.isfinite(threshold):
        raise ValueError("threshold must be a finite number")
    raw = path.read_bytes()
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError(f"{path.name} exceeds {MAX_INPUT_BYTES} bytes")
    detected = _detect(path, raw) if fmt == "auto" else fmt
    if detected == "junit":
        run = _junit(raw)
    elif detected == "inspect":
        run = _inspect(_inspect_document(path, raw), threshold, keep_messages)
    else:
        run = _promptfoo(_json(raw, path))
    if not run["cases"]:
        raise ValueError(f"{path.name} contains no scored cases")
    # Recorded inputs and expected answers per case. Used only to scan harness files
    # for verbatim leakage; never part of the diff output.
    run.setdefault("material", {})
    run.setdefault("usage", {})
    run.setdefault("outputs", {})
    run.setdefault("samples", {})
    run.setdefault("generate_config", {})
    run.setdefault(
        "graders",
        {
            "subject_models": [],
            "grader_models": [],
            "self_graded": [],
            "default_grader_checks": [],
            "model_graded_checks": [],
        },
    )
    run["format"] = detected
    run["threshold"] = threshold
    run["source"] = {"name": path.name, "sha256": hashlib.sha256(raw).hexdigest()}
    return run


def diff(baseline: dict, current: dict) -> dict:
    """Classify every (case, check) by how its pass count changed."""
    if baseline["format"] != current["format"]:
        raise ValueError(
            f"inputs use different formats: {baseline['format']} and {current['format']}"
        )
    for field in ("task",):
        before, after = baseline["identity"].get(field), current["identity"].get(field)
        if before is not None and after is not None and before != after:
            raise ValueError(f"inputs are not comparable: {field} {before!r} != {after!r}")
    if baseline["format"] == "inspect":
        _require_same_numeric_threshold(baseline, current)
    changes, unchanged = [], 0
    for case_id in sorted(set(baseline["cases"]) | set(current["cases"])):
        before_checks = baseline["cases"].get(case_id, {})
        after_checks = current["cases"].get(case_id, {})
        for check in sorted(set(before_checks) | set(after_checks)):
            before = _tally(before_checks.get(check))
            after = _tally(after_checks.get(check))
            kind = _classify(before, after)
            errored = check in ERROR_CHECKS or (
                current["format"] == "junit" and _junit_errored(after_checks.get(check))
            )
            if kind is None and errored and not _measured(after_checks):
                # The case errored and nothing in the current run assessed it: not "unchanged".
                kind = "unassessed"
            if kind is None:
                unchanged += 1
                continue
            row = {"case_id": case_id, "check": check, "kind": kind}
            for label, tally, attempts in (
                ("baseline", before, before_checks.get(check)),
                ("current", after, after_checks.get(check)),
            ):
                row[label] = tally
                if attempts:
                    row[f"{label}_detail"] = _detail(attempts)
            noise = _within_sampling_noise(before, after)
            if noise is not None:
                row["within_sampling_noise"] = noise
            conflicts = grading_conflicts(
                [
                    (before_checks.get(check), baseline["outputs"].get(case_id, {}).get(check)),
                    (after_checks.get(check), current["outputs"].get(case_id, {}).get(check)),
                ]
            )
            if conflicts:
                # The recorded output is byte-identical but the verdict differs, so this
                # change reflects the grader (nondeterminism or a revision), not the agent.
                row["same_output_different_verdict"] = conflicts
            changes.append(row)
    order = {kind: index for index, kind in enumerate(KINDS)}
    changes.sort(key=lambda row: (order[row["kind"]], row["case_id"], row["check"]))
    found = Counter(row["kind"] for row in changes)
    # less_covered is an additive schema-v1 value: it is listed only when present, so
    # comparisons with equal coverage keep exactly the counts earlier releases recorded.
    counts = {kind: found[kind] for kind in KINDS if kind != "less_covered" or found[kind]}
    counts["unchanged"] = unchanged
    blocking = sum(found[kind] for kind in BLOCKING)
    incomplete = current["incomplete"]
    # A baseline that did not finish is missing evidence: its absent checks would read as
    # "added", which never blocks, so an unfinished baseline fails the gate as well.
    baseline_incomplete = bool(baseline.get("incomplete"))
    # Article principle (low variance / gain must exceed eval noise): a change whose
    # baseline and current pass proportions have overlapping Wilson intervals cannot be
    # told apart from repeat-sampling variation at the recorded attempt count. This is a
    # descriptive annotation for reviewers, not a significance test; it never relaxes the
    # gate, which stays strict on every blocking change.
    grader_changes = sum(1 for row in changes if row.get("same_output_different_verdict"))
    blocking_within_noise = sum(
        1 for row in changes if row["kind"] in BLOCKING and row.get("within_sampling_noise") is True
    )
    return {
        "schema_version": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "format": baseline["format"],
        "baseline": _summary(baseline),
        "current": _summary(current),
        "counts": counts,
        "numeric_pass_threshold": current["threshold"],
        "blocking_changes": blocking,
        "blocking_changes_within_sampling_noise": blocking_within_noise,
        "changes_with_same_output_different_verdict": grader_changes,
        # Additive schema-v1 key, present only when true (the less_covered convention).
        **({"baseline_incomplete": True} if baseline_incomplete else {}),
        "current_incomplete": incomplete,
        "gate_passed": blocking == 0 and not incomplete and not baseline_incomplete,
        "changes": changes,
        "interpretation": INTERPRETATION,
        "sampling_noise_note": SAMPLING_NOISE_NOTE,
        "usage": compare_usage(baseline, current),
    }


def render_markdown(result: dict, limit: int = 50) -> str:
    """A GitHub-flavored summary suitable for $GITHUB_STEP_SUMMARY or a PR comment."""
    counts = result["counts"]
    verdict = (
        "No check lost passes"
        if result["gate_passed"]
        else f"{result['blocking_changes']} check(s) lost passes or coverage"
        if result["blocking_changes"]
        else "the baseline and current runs are incomplete"
        if result.get("baseline_incomplete") and result["current_incomplete"]
        else "the baseline run is incomplete"
        if result.get("baseline_incomplete")
        else "the current run is incomplete"
    )
    # Only for the opt-in gates, so summaries without them keep their earlier heading.
    extra = []
    if result.get("regression_suite_required") and not result.get("regression_suite_passed"):
        extra.append("regression-suite case(s) did not succeed on every trial")
    if result.get("f2p_required") and not result.get("f2p_passed"):
        extra.append("fail_to_pass/pass_to_pass contract not met")
    if extra:
        verdict = "; ".join(extra) if result["gate_passed"] else "; ".join([verdict, *extra])
    lines = [f"### EvalArc: {verdict}", ""]
    lines += ["| | Baseline | Current |", "| --- | ---: | ---: |"]
    before, after = result["baseline"], result["current"]
    for label, key in (("Headline metric", "headline"), ("Checks passed", "check_pass_rate")):
        lines.append(f"| {label} | {_value(before[key])} | {_value(after[key])} |")
    if before["check_pass_rate"].get("interval_95") and after["check_pass_rate"].get("interval_95"):
        lines.append(
            f"| 95% interval | {_interval(before['check_pass_rate'])} | "
            f"{_interval(after['check_pass_rate'])} |"
        )
    lines.append(f"| Cases | {before['cases']} | {after['cases']} |")
    if result["current_incomplete"]:
        status = _inline_code_text(after["identity"].get("status"))
        lines += ["", f"The current run did not finish (status `{status}`); the gate fails."]
    if result.get("baseline_incomplete"):
        # Escape the untrusted status like a table cell, then code-format it explicitly
        # so the line matches the current-run message: (status `error`).
        status = _inline_code_text(before["identity"].get("status"))
        lines += [
            "",
            f"The baseline run did not finish (status `{status}`); the gate fails because "
            "checks missing from it cannot be compared. "
            f"{counts.get('added', 0)} check(s) appear only in the current run. "
            "Rerun the baseline to completion.",
        ]
    if before["headline"] and before["headline"].get("name"):
        name = _inline_code_text(before["headline"]["name"])
        lines += ["", f"Headline metric: `{name}` from the source tool."]
    graded = result.get("changes_with_same_output_different_verdict") or 0
    if graded:
        lines += [
            "",
            f"{graded} change(s) have a byte-identical recorded output graded differently: "
            "the grader changed or is nondeterministic, not the agent. Check the grader "
            "before attributing these to the change.",
        ]
    within = result.get("blocking_changes_within_sampling_noise") or 0
    if within:
        lines += [
            "",
            f"{within} of {result['blocking_changes']} blocking change(s) are within sampling "
            "noise: the recorded attempts cannot separate them from repeat-sampling variation. "
            "The gate still fails; record more attempts per check to resolve them.",
        ]
    lines += [
        "",
        " · ".join(
            f"**{counts.get(kind, 0)}** {kind.replace('_', ' ')}"
            for kind in (*KINDS, "unchanged")
            if counts.get(kind, 0) or kind in ("regressed", "unchanged")
        ),
        "",
    ]
    if result["changes"]:
        lines += [
            "| Change | Case | Check | Baseline | Current |",
            "| --- | --- | --- | ---: | ---: |",
        ]
        for row in result["changes"][:limit]:
            kind = row["kind"].replace("_", " ")
            if row.get("within_sampling_noise") is True:
                kind += " (within noise)"
            if row.get("same_output_different_verdict"):
                kind += " (same output, new verdict)"
            if row.get("suite"):
                kind += f" · {row['suite']}"
            lines.append(
                f"| {kind} | {_cell(row['case_id'])} | "
                f"{_cell(row['check'])} | {_fraction(row['baseline'])} | "
                f"{_fraction(row['current'])} |"
            )
        if len(result["changes"]) > limit:
            lines.append(f"\n{len(result['changes']) - limit} more changes are in `diff.json`.")
        lines.append("")
    # Empty unless a change blocks the gate, so other summaries keep their exact text.
    lines += _blocking_markdown(result, limit)
    if result.get("generalization") or result.get("leakage"):
        from evalarc.generalization import render_markdown as split_markdown

        lines.append(split_markdown(result))
    from evalarc import usage as usage_report

    if usage_report.shown(result):
        lines.append(usage_report.render_markdown(result))
    if result.get("suites"):
        from evalarc.suite_report import render_markdown as suites_markdown

        lines.append(suites_markdown(result))
    if result.get("case_attributes"):
        from evalarc.suite_report import attributes_markdown

        lines.append(attributes_markdown(result))
    lines.append(f"<sub>{result['interpretation']}</sub>")
    return "\n".join(lines) + "\n"


def render_html(result: dict, destination: Path) -> None:
    from evalarc.report import _card, _esc, _page, _table, _tone, _verdict

    before, after = result["baseline"], result["current"]
    passed = (
        result["gate_passed"]
        and result.get("generalization_passed", True)
        and (result.get("cost_gate") or {}).get("passed", True)
        and result.get("regression_suite_passed", True)
        and result.get("f2p_passed", True)
    )
    reasons = []
    if result["blocking_changes"]:
        reasons.append(f"{result['blocking_changes']} check(s) lost passes or coverage")
    if result["current_incomplete"]:
        reasons.append("the current run is incomplete")
    if result.get("baseline_incomplete"):
        reasons.append("the baseline run is incomplete")
    if result.get("generalization_required") and not result.get("generalization_passed"):
        reasons.append("generalization was required and not shown")
    if result.get("cost_gate") and not result["cost_gate"]["passed"]:
        reasons.append("the cost gate failed")
    if result.get("regression_suite_required") and not result.get("regression_suite_passed"):
        reasons.append("a regression-suite case did not succeed on every trial")
    if result.get("f2p_required") and not result.get("f2p_passed"):
        reasons.append("a fail_to_pass case is unresolved or a pass_to_pass case broke")
    within = result.get("blocking_changes_within_sampling_noise") or 0
    if passed:
        next_step = ""
    elif result.get("baseline_incomplete") and not result["blocking_changes"]:
        # No blocking rows exist to read; the missing evidence is in the baseline.
        next_step = "Rerun the baseline to completion and compare again."
    elif (
        result["gate_passed"]
        and result.get("f2p_required")
        and not result.get("f2p_passed")
        and result.get("regression_suite_passed", True)
    ):
        # Only on the opt-in gate: no blocking rows exist; the contract table explains it.
        next_step = "Read the fail-to-pass and pass-to-pass cases under Case attributes."
    else:
        next_step = "Read the blocking rows below and their evidence"
        if within:
            next_step += (
                f"; {within} {'is' if within == 1 else 'are'} within sampling noise, so record "
                "more attempts"
            )
        next_step += "."
    body = _verdict(
        passed,
        "Gate passed: no check lost passes" if passed else "Gate failed",
        "; ".join(reasons).capitalize() + "." if reasons else "",
        next_step,
    )
    body += (
        f"<p>{_esc(result['format'])} results · {_esc(before['source']['name'])} → "
        f'{_esc(after["source"]["name"])}</p><div class="cards">'
        + _card(_value(before["headline"]), f"baseline {_metric_name(before)}")
        + _card(_value(after["headline"]), f"current {_metric_name(after)}")
        + _card(
            result["blocking_changes"],
            "checks lost passes or coverage",
            alert=not result["gate_passed"],
        )
        + _card(result["counts"]["improved"], "checks improved")
        + "</div>"
    )
    if result["changes"]:
        body += (
            '<h2>Changed checks</h2><div class="scroll"><table><thead><tr><th>Change</th>'
            "<th>Case</th><th>Check</th><th>Baseline passes</th><th>Current passes</th>"
            "<th>Current evidence</th></tr></thead><tbody>"
        )
        for row in result["changes"]:
            detail = row.get("current_detail") or row.get("baseline_detail") or []
            evidence = "; ".join(dict.fromkeys(i["evidence"] for i in detail if i.get("evidence")))
            tone = "bad" if row["kind"] in BLOCKING else "ok"
            change_label = row["kind"].replace("_", " ")
            if row.get("within_sampling_noise") is True:
                change_label += " · within noise"
            if row.get("same_output_different_verdict"):
                change_label += " · same output, new verdict"
            if row.get("suite"):
                change_label += f" · {row['suite']} suite"
            body += (
                f"<tr><td>{_tone(change_label, tone)}</td>"
                f"<td><code>{_esc(row['case_id'])}</code></td><td>{_esc(row['check'])}</td>"
                f"<td>{_esc(_fraction(row['baseline']))}</td>"
                f"<td>{_esc(_fraction(row['current']))}</td>"
                f"<td>{_esc(evidence[:400] or '—')}</td></tr>"
            )
        body += "</tbody></table></div>"
    else:
        body += "<p>Every recorded check has the same pass count.</p>"
    # Empty unless a change blocks the gate, so other reports keep their exact HTML.
    body += _blocking_html(result, _esc, _table, _tone)
    if result.get("generalization") or result.get("leakage"):
        from evalarc.generalization import render_html as split_html

        body += split_html(result)
    from evalarc import usage as usage_report

    if usage_report.shown(result):
        body += usage_report.render_html(result)
    if result.get("suites"):
        from evalarc.suite_report import render_html as suites_html

        body += suites_html(result, _esc)
    if result.get("case_attributes"):
        from evalarc.suite_report import attributes_html

        body += attributes_html(result, _esc)
    body += (
        '<h2>Inputs</h2><p class="metadata">'
        + "<br>".join(
            f"{label}: {_esc(run['source']['name'])} · SHA-256 {_esc(run['source']['sha256'])}"
            f" · {_esc(json.dumps(run['identity'], ensure_ascii=False))}"
            for label, run in (("Baseline", before), ("Current", after))
        )
        + '</p><p><a href="diff.json">Diff JSON</a> · <a href="summary.md">Markdown summary</a>'
        f"</p><footer>{_esc(result['interpretation'])}"
        + (
            f" {_esc(result['sampling_noise_note'])}"
            if result.get("blocking_changes_within_sampling_noise")
            else ""
        )
        + "</footer>"
    )
    _page("Results diff", "Changed checks.", body, destination)


# --- input formats -----------------------------------------------------------


def _detect(path: Path, raw: bytes) -> str:
    if path.suffix == ".eval" or raw[:4] == b"PK\x03\x04":
        return "inspect"
    if path.suffix == ".xml" or raw.lstrip()[:1] == b"<":
        return "junit"
    document = _json(raw, path)
    if isinstance(document, dict) and isinstance(document.get("eval"), dict):
        return "inspect"
    if isinstance(document, dict) and isinstance(document.get("results"), dict):
        return "promptfoo"
    raise ValueError(f"cannot detect the format of {path.name}; pass --format")


def _json(raw: bytes, path: Path) -> object:
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{path.name} is not JSON: {error}") from None


def _archive_json(path: Path, archive: zipfile.ZipFile, item: zipfile.ZipInfo) -> object:
    """Parse one .eval member; on failure name the archive and the escaped member."""
    raw = archive.read(item)
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"{path.name} member {_shown_id(item.filename)} is not valid JSON: {error}. "
            "Re-export the log from Inspect (inspect log dump LOG.eval > LOG.json) or rerun "
            "the evaluation instead of editing the archive."
        ) from None


def _inspect_document(path: Path, raw: bytes) -> dict:
    if raw[:4] != b"PK\x03\x04":
        document = _json(raw, path)
        if not isinstance(document, dict):
            raise ValueError("Inspect log must be a JSON object")
        return document
    try:
        with zipfile.ZipFile(path) as archive:
            members = {PurePosixPath(item.filename): item for item in archive.infolist()}
            if sum(item.file_size for item in members.values()) > MAX_INPUT_BYTES:
                raise ValueError(f"{path.name} expands beyond {MAX_INPUT_BYTES} bytes")
            header = PurePosixPath("header.json")
            if header not in members:
                raise ValueError(f"{path.name} has no header.json; the run may be incomplete")
            document = _archive_json(path, archive, members[header])
            if not isinstance(document, dict):
                shown = _shown_id(members[header].filename)
                raise ValueError(
                    f"{path.name} member {shown} must be a JSON object "
                    f"(got {_json_type(document)}): the archive is not a usable Inspect log. "
                    "Re-export it from Inspect or rerun the evaluation."
                )
            document["samples"] = [
                _archive_json(path, archive, item)
                for name, item in sorted(members.items())
                if name.parent == PurePosixPath("samples") and name.suffix == ".json"
            ]
    except NotImplementedError:
        raise ValueError(
            f"this Python cannot decompress {path.name} (Inspect uses zstd; Python 3.14+ "
            "reads it). Convert it with `inspect log dump LOG.eval > LOG.json`, or run "
            "Inspect with `--log-format json`."
        ) from None
    except zipfile.BadZipFile as error:
        raise ValueError(f"{path.name} is not a readable Inspect log: {error}") from None
    return document


def _inspect(document: dict, threshold: float, keep_messages: bool = False) -> dict:
    spec = document.get("eval")
    if not isinstance(spec, dict) or not isinstance(document.get("samples"), list):
        raise ValueError("not an Inspect log: expected `eval` and `samples`")
    if not document["samples"]:
        raise ValueError("Inspect log has no samples; rerun without --no-log-samples")
    cases: dict[str, dict[str, list]] = {}
    material: dict[str, list] = {}
    usage: dict[str, list] = {}
    outputs: dict[str, dict[str, list]] = {}
    samples_meta: dict[str, list] = {}
    seen: set[tuple[str, object]] = set()
    ids_seen: set[str] = set()
    # case_id -> how its first copy without an integer epoch was shown in errors.
    without_epoch: dict[str, str] = {}
    for position, sample in enumerate(document["samples"]):
        # Validate identity before any bookkeeping: a non-object sample or an unusable id
        # would otherwise crash with an internal error or invent a case such as "None".
        if not isinstance(sample, dict):
            raise ValueError(
                f"Inspect log sample at position {position} is not an object "
                f"(got {_json_type(sample)}): each sample must be a JSON object with an id. "
                "Re-export the log from Inspect (inspect log dump) instead of editing it."
            )
        sample_id = sample.get("id")
        if (
            "id" not in sample
            or isinstance(sample_id, bool)
            or not isinstance(sample_id, (int, str))
        ):
            if "id" in sample:
                shown, kind = _shown_id(sample_id), _json_type(sample_id)
            else:
                shown, kind = "missing", "missing"
            raise ValueError(
                f"Inspect log sample at position {position} has an invalid id {shown} "
                f"({kind}): expected an integer or a string. A sample without a stable id "
                "cannot be matched between runs. Re-export the log from Inspect "
                "(inspect log dump) instead of editing it."
            )
        case_id = str(sample_id)
        epoch = sample.get("epoch")
        valid_epoch = isinstance(epoch, int) and not isinstance(epoch, bool)
        got = None
        if not valid_epoch:
            got = f"{_shown_id(epoch)} ({_json_type(epoch)})" if "epoch" in sample else "missing"
        # Without a usable epoch, a repeated id cannot be a distinct repeat: the copy
        # would count as an extra attempt and hide a less_covered change. This holds
        # when any copy has a null, boolean, string or other non-integer epoch, or when
        # copies mix an integer epoch with a missing one. Older logs whose copies of an
        # id all omit the epoch key keep their existing behavior: each copy is an attempt.
        earlier = without_epoch.get(case_id)
        legacy = got == "missing" and earlier == "missing"
        repeated = case_id in ids_seen and (got is not None or earlier is not None)
        if repeated and not legacy:
            shown = earlier if earlier is not None else got
            raise ValueError(
                f"Inspect log has duplicate sample {_shown_id(sample['id'])} without a valid "
                f"epoch (got {shown}): a sample repeated without an integer epoch would count "
                "as an extra attempt and overstate coverage. Re-export the log from Inspect "
                "(inspect log dump) instead of merging or editing it."
            )
        if valid_epoch:
            # A repeated (id, epoch) pair would silently count as an extra attempt and
            # overstate coverage. Ids 7 and "7" collide because case_id is str(id).
            key = (case_id, epoch)
            if key in seen:
                raise ValueError(
                    f"Inspect log has duplicate sample {_shown_id(sample['id'])} epoch {epoch}: "
                    "each sample and epoch must appear once, or the copy would count as an "
                    "extra attempt. Re-export the log from Inspect (inspect log dump) instead "
                    "of merging or editing it."
                )
            seen.add(key)
        else:
            without_epoch.setdefault(case_id, got)
        ids_seen.add(case_id)
        checks = cases.setdefault(case_id, {})
        _add_material(material, case_id, "input", _message_text(sample.get("input")))
        usage.setdefault(case_id, []).append(inspect_usage(sample))
        meta = _inspect_output(sample)
        messages = sample.get("messages")
        if isinstance(messages, list):
            # Kept on the attempt metadata only (never serialized as is): transcript counts
            # for --transcript-metrics and bounded excerpts for judge-packet.
            meta["transcript"] = transcript_counts(messages, sample.get("error_retries"))
            if keep_messages:
                meta["messages"] = messages
        samples_meta.setdefault(case_id, []).append(meta)
        digest = meta["output_sha256"]
        target = sample.get("target")
        for item in target if isinstance(target, list) else [target]:
            _add_material(material, case_id, "expected", item)
        error = sample.get("error")
        scores = sample.get("scores") or {}
        if not isinstance(scores, dict):
            # A truthy non-object scores value cannot be iterated as scorers; rejecting the
            # whole log keeps a malformed record from hiding its checks from the comparison.
            raise ValueError(
                f"Inspect log sample {_shown_id(sample['id'])} at position {position} has "
                f"scores of type {_json_type(scores)}: expected an object mapping scorer "
                "names to scores. A sample whose scores cannot be read would hide its checks "
                "from the comparison. Re-export the log from Inspect (inspect log dump) "
                "instead of editing it."
            )
        if error:
            # Kept on the attempt metadata only (not serialized): an errored sample is
            # not a successful case-level trial even when some scorers recorded a pass.
            meta["errored"] = True
        if error and not scores:
            message = error.get("message") if isinstance(error, dict) else str(error)
            checks.setdefault("sample error", []).append(_attempt(None, message))
            _record(outputs, meta, case_id, "sample error", None, checks)
            continue
        for scorer, score in scores.items():
            value, evidence = score, None
            if isinstance(score, dict):
                value = score.get("value")
                evidence = score.get("explanation") or score.get("answer")
            if isinstance(value, dict):
                for key, item in value.items():
                    checks.setdefault(f"{scorer}/{key}", []).append(
                        _attempt(_inspect_passed(item, threshold), evidence, item)
                    )
                    _record(outputs, meta, case_id, f"{scorer}/{key}", digest, checks)
            else:
                checks.setdefault(scorer, []).append(
                    _attempt(_inspect_passed(value, threshold), evidence, value)
                )
                _record(outputs, meta, case_id, scorer, digest, checks)
    headline = None
    # Each check below fires only where this block used to raise an internal exception,
    # in the same read order, so every log that loaded before keeps the same headline.
    # Falsy values still count as absent, and unread groups or metrics stay unread.
    results = document.get("results") or {}
    if not isinstance(results, dict):
        raise _headline_error("results", "an object", results)
    marker = results.get("headline") or {}
    scores = results.get("scores") or []
    if not isinstance(scores, list):
        raise _headline_error("results.scores", "an array", scores)
    for index, group in enumerate(scores):
        where = f"results.scores[{index}]"
        if not isinstance(group, dict):
            raise _headline_error(where, "an object", group)
        metrics = group.get("metrics") or {}
        if not isinstance(marker, dict):
            raise _headline_error("results.headline", "an object", marker)
        wanted = marker.get("metric") if group.get("name") == marker.get("score") else None
        # A non-object metrics value is named only where reading it used to raise,
        # so a non-object value that yielded a headline (or none) before still does.
        if not marker and metrics:
            try:
                wanted = next(iter(metrics))
            except TypeError:
                raise _headline_error(f"{where}.metrics", "an object", metrics) from None
        if isinstance(metrics, dict) and isinstance(wanted, (list, dict)):
            raise _headline_error("results.headline.metric", "a string", wanted)
        try:
            found = wanted in metrics
        except TypeError:
            if isinstance(metrics, dict):
                raise
            raise _headline_error(f"{where}.metrics", "an object", metrics) from None
        if found:
            try:
                entry = metrics[wanted]
            except (TypeError, IndexError):
                if isinstance(metrics, dict):
                    raise
                raise _headline_error(f"{where}.metrics", "an object", metrics) from None
            if not isinstance(entry, dict):
                if isinstance(metrics, dict):
                    raise _headline_error(
                        f"{where}.metrics[{_shown_id(wanted)}]", "an object", entry
                    )
                raise _headline_error(f"{where}.metrics", "an object", metrics)
            value = entry.get("value")
            finite = isinstance(value, (int, float)) and math.isfinite(value)
            if "name" not in group:
                raise _headline_error(f"{where}.name", "present", _MISSING)
            headline = {"name": f"{group['name']} {wanted}", "value": value if finite else None}
            break
    # Falsy values (missing, null, {}, [], "", 0, false) still mean "no config", as before.
    config = spec.get("config") or {}
    if not isinstance(config, dict):
        raise ValueError(
            f"Inspect log field eval.config must be an object (got {_json_type(config)}): "
            "the run's epoch setting cannot be read. Re-export the log from Inspect "
            "(inspect log dump) instead of editing it."
        )
    return {
        "identity": {
            "task": spec.get("task"),
            "model": spec.get("model"),
            "status": document.get("status"),
            "epochs": config.get("epochs"),
        },
        "headline": headline,
        "cases": cases,
        "material": material,
        "usage": usage,
        "outputs": outputs,
        "samples": samples_meta,
        "graders": _inspect_graders(spec),
        "generate_config": _generate_config(spec.get("model_generate_config")),
        "incomplete": document.get("status") not in (None, "success"),
    }


_MISSING = object()


def _headline_error(field: str, expected: str, value: object) -> ValueError:
    """Name a malformed field of an Inspect results section and the recovery step."""
    got = "missing" if value is _MISSING else _json_type(value)
    return ValueError(
        f"Inspect log field {field} must be {expected} (got {got}): the headline score "
        "cannot be read. Re-export the log from Inspect (inspect log dump) instead of "
        "editing it."
    )


def _shown_id(value: object, limit: int = 80) -> str:
    """Render an untrusted sample id safely: repr() escapes control characters."""
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _json_type(value: object) -> str:
    """Name the JSON type of a decoded value for error messages."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _inspect_passed(value: object, threshold: float) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in ("C",):
        return True
    if value in ("I", "N", "P"):
        return False
    if isinstance(value, (int, float)) and math.isfinite(value):
        return value >= threshold
    return None


def _promptfoo(document: object) -> dict:
    summary = document.get("results") if isinstance(document, dict) else None
    if not isinstance(summary, dict) or not isinstance(summary.get("results"), list):
        raise ValueError("not a promptfoo output: expected results.results[]")
    rows = summary["results"]
    # Every later step reads each row, its testCase and its gradingResult with .get,
    # so a value that is not an object is malformed input rather than a crash.
    for position, row in enumerate(rows):
        field = f"results.results[{position}]"
        if not isinstance(row, dict):
            raise _promptfoo_row_error(field, row)
        test_case = row.get("testCase")
        if test_case and not isinstance(test_case, dict):
            raise _promptfoo_row_error(f"{field}.testCase", test_case)
        # Test variables are read as a mapping (case inputs, labels). No test label
        # here because a label may be derived from vars.
        variables = row.get("vars")
        if variables and not isinstance(variables, dict):
            raise _promptfoo_row_error(f"{field}.vars", variables)
        graded = row.get("gradingResult")
        if graded and not isinstance(graded, dict):
            raise _promptfoo_row_error(f"{field}.gradingResult", graded, _test_label(row))
        component_results = graded.get("componentResults") if graded else None
        component_field = f"{field}.gradingResult.componentResults"
        if component_results and not isinstance(component_results, list):
            raise _promptfoo_row_error(
                component_field, component_results, _test_label(row), expected="an array"
            )
        for entry_index, entry in enumerate(component_results or []):
            entry_field = f"{component_field}[{entry_index}]"
            if not isinstance(entry, dict):
                raise _promptfoo_row_error(entry_field, entry, _test_label(row))
            entry_assertion = entry.get("assertion")
            if entry_assertion and not isinstance(entry_assertion, dict):
                raise _promptfoo_row_error(
                    f"{entry_field}.assertion", entry_assertion, _test_label(row)
                )
        # The provider names the subject model; a falsy value counts as absent, and
        # anything else must be a name or an object with label / id.
        provider = row.get("provider")
        if provider and not isinstance(provider, (str, dict)):
            raise _promptfoo_row_error(
                f"{field}.provider", provider, _test_label(row), expected="a string or an object"
            )
    providers = {_provider(row) for row in rows}
    for row in rows:
        prompt_idx = row.get("promptIdx")
        # promptIdx is part of the duplicate key and of the prompt set, so a list or
        # object (unhashable) is malformed input rather than a crash.
        if isinstance(prompt_idx, (list, dict)):
            raise ValueError(
                f"promptfoo output has an invalid promptIdx {_shown_id(prompt_idx)} "
                f"(test {_shown_id(_test_label(row))}): expected an integer, a string or "
                "null. Re-export with promptfoo eval --output instead of editing results."
            )
    prompts = {row.get("promptIdx") for row in rows}
    # Repeats (--repeat) share a description and vars but get new test indexes, so
    # only distinct vars distinguish two tests that have the same description.
    variants: dict[str, set] = {}
    for row in rows:
        variants.setdefault(_test_label(row), set()).add(_vars(row))
    cases: dict[str, dict[str, list]] = {}
    material: dict[str, list] = {}
    usage: dict[str, list] = {}
    outputs: dict[str, dict[str, list]] = {}
    samples_meta: dict[str, list] = {}
    grader_models: set[str] = set()
    model_graded: set[str] = set()
    seen: set[tuple] = set()
    for row_position, row in enumerate(rows):
        test_idx = row.get("testIdx")
        if isinstance(test_idx, int) and not isinstance(test_idx, bool):
            # --repeat gives each repeat a new testIdx, so the same (testIdx, promptIdx,
            # provider) twice is a copy left by merging or editing. Counting it as another
            # attempt would overstate coverage, as with duplicate Inspect samples.
            key = (test_idx, row.get("promptIdx"), _provider(row))
            if key in seen:
                raise ValueError(
                    f"promptfoo output has duplicate result testIdx {test_idx} "
                    f"promptIdx {_shown_id(row.get('promptIdx'))} "
                    f"provider {_shown_id(_provider(row))} "
                    f"(test {_shown_id(_test_label(row))}): each test, prompt and provider "
                    "must appear once, or the copy would count as an extra attempt and "
                    "overstate coverage. Re-export with promptfoo eval --output instead of "
                    "merging or editing results."
                )
            seen.add(key)
        label = _test_label(row)
        if len(variants[label]) > 1 and label != _vars(row):
            label = f"{label} {_vars(row)}"
        if len(providers) > 1:
            label += f" · {_provider(row)}"
        if len(prompts) > 1:
            label += f" · prompt {row.get('promptIdx')}"
        checks = cases.setdefault(label, {})
        grading = row.get("gradingResult") or {}
        components = grading.get("componentResults") or []
        # Test variables are the case inputs. The rendered prompt is built by the
        # harness itself, so scanning it would report the template as a leak.
        for value in (row.get("vars") or {}).values():
            _add_material(material, label, "input", value)
        usage.setdefault(label, []).append(promptfoo_usage(row))
        meta = _promptfoo_output(row)
        samples_meta.setdefault(label, []).append(meta)
        digest = meta["output_sha256"]
        # testCase.options is read as a mapping for its grader provider. Empty or false
        # values count as absent; any other non-object would crash the grader lookup.
        options = (row.get("testCase") or {}).get("options")
        if options and not isinstance(options, dict):
            raise _promptfoo_row_error(
                f"results.results[{row_position}].testCase.options", options, _test_label(row)
            )
        grader_models |= _promptfoo_graders(row, components)
        declared = (row.get("testCase") or {}).get("assert")
        assertions = (
            declared
            if isinstance(declared, list)
            else [component.get("assertion") for component in components]
        )
        for assertion in assertions:
            if isinstance(assertion, dict) and _answer_assertion(assertion.get("type")):
                _add_material(material, label, "expected", assertion.get("value"))
        if row.get("failureReason") == 2 or (row.get("error") and not grading):
            checks.setdefault("provider error", []).append(_attempt(None, row.get("error")))
            _record(outputs, meta, label, "provider error", None, checks)
            continue
        if not components:
            passed = row.get("success")
            checks.setdefault("success", []).append(
                _attempt(passed if isinstance(passed, bool) else None, grading.get("reason"))
            )
            _record(outputs, meta, label, "success", digest, checks)
            continue
        names = Counter()
        for component in components:
            name = _assertion_name(component.get("assertion") or {})
            names[name] += 1
            if names[name] > 1:
                name = f"{name} #{names[name]}"
            passed = component.get("pass")
            if str((component.get("assertion") or {}).get("type") or "") in MODEL_ASSERTIONS:
                model_graded.add(name)
            checks.setdefault(name, []).append(
                _attempt(
                    passed if isinstance(passed, bool) else None,
                    component.get("reason"),
                    component.get("score"),
                )
            )
            _record(outputs, meta, label, name, digest, checks)
    # Falsy stats (missing, null, {}, [], "", 0, false) still mean "no headline", as before.
    counts = _promptfoo_stats(summary.get("stats") or {})
    total = sum(counts.values())
    headline = (
        {"name": "promptfoo pass rate", "value": counts["successes"] / total} if total else None
    )
    # Falsy values (missing, null, {}, [], "", 0, false) still mean "no config", as before.
    config = document.get("config") or {}
    if not isinstance(config, dict):
        raise ValueError(
            f"promptfoo output field config must be an object (got {_json_type(config)}): "
            "the run description cannot be read. Re-export with promptfoo eval --output "
            "instead of editing results."
        )
    return {
        "identity": {
            "description": config.get("description"),
            "providers": sorted(providers),
            "version": summary.get("version"),
        },
        "headline": headline,
        "cases": cases,
        "material": material,
        "usage": usage,
        "outputs": outputs,
        "samples": samples_meta,
        "graders": {
            "subject_models": sorted(providers),
            "grader_models": sorted(grader_models),
            "self_graded": sorted(providers & grader_models),
            "default_grader_checks": [],
            "model_graded_checks": sorted(model_graded),
        },
        "incomplete": False,
    }


def _promptfoo_row_error(
    field: str, value: object, label: object = None, expected: str = "an object"
) -> ValueError:
    test = f" (test {_shown_id(label)})" if label is not None else ""
    return ValueError(
        f"promptfoo output field {field} must be {expected} (got {_json_type(value)}){test}: "
        "the result row cannot be read. Re-export with promptfoo eval --output instead of "
        "editing results."
    )


def _promptfoo_stats(stats: object) -> dict:
    """Read the three counts behind the promptfoo pass-rate headline.

    A missing or null count is 0. Other stats keys (tokenUsage, durations, ...) are
    neither read nor validated, so newer promptfoo versions keep working.
    """
    if not isinstance(stats, dict):
        raise _promptfoo_stats_error("results.stats", stats, "an object")
    counts = {}
    for key in ("successes", "failures", "errors"):
        value = stats.get(key)
        if value is None:
            counts[key] = 0
            continue
        # bool is a subclass of int, so true would otherwise count as one.
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise _promptfoo_stats_error(f"results.stats.{key}", value, "a non-negative integer")
        counts[key] = value
    return counts


def _promptfoo_stats_error(field: str, value: object, expected: str) -> ValueError:
    return ValueError(
        f"promptfoo output field {field} must be {expected} (got {_json_type(value)}): "
        "the pass-rate headline cannot be read. Re-export with promptfoo eval --output "
        "instead of editing results."
    )


def _provider(row: dict) -> str:
    provider = row.get("provider") or {}
    if isinstance(provider, str):
        return provider
    return str(provider.get("label") or provider.get("id") or "provider")


def _vars(row: dict) -> str:
    return json.dumps(row.get("vars") or {}, sort_keys=True, ensure_ascii=False)


def _test_label(row: dict) -> str:
    test = row.get("testCase") or {}
    if test.get("description"):
        return str(test["description"])
    return _vars(row) if row.get("vars") else f"test {row.get('testIdx')}"


def _assertion_name(assertion: dict) -> str:
    if assertion.get("metric"):
        return str(assertion["metric"])
    kind = str(assertion.get("type") or "assertion")
    value = assertion.get("value")
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).replace("\n", " ")
        return f"{kind}: {text[:60]}{'…' if len(text) > 60 else ''}"
    return kind


def _junit(raw: bytes) -> dict:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError("JUnit XML with a DTD or entities is not accepted")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as error:
        raise ValueError(f"not JUnit XML: {error}") from None
    if root.tag not in ("testsuites", "testsuite"):
        raise ValueError("not JUnit XML: expected <testsuites> or <testsuite>")
    cases: dict[str, dict[str, list]] = {}
    usage: dict[str, list] = {}
    # Element.iter includes the element itself, so a root <testsuite> is visited first
    # and then every nested <testsuite> at any depth. A <testsuites> root is not a suite
    # but may hold testcases directly, so it is read as well. Each testcase is read only
    # from its direct parent via findall, so none is counted twice.
    suites = list(root.iter("testsuite"))
    # The <testsuites> name describes the whole report: it is neither a suite nor an owner.
    names = {suite.get("name") for suite in suites}
    if root.tag == "testsuites":
        suites.insert(0, root)
    for suite in suites:
        suite_name = suite.get("name") if suite.tag == "testsuite" else None
        for position, case in enumerate(suite.findall("testcase")):
            name = case.get("name")
            if name is None or not name.strip():
                # An unnamed testcase cannot be paired across runs, and every unnamed
                # testcase in a suite would merge into one check and hide a swap.
                if suite.tag == "testsuites":
                    where = "the <testsuites> root"
                else:
                    where = f"suite {repr(suite_name) if suite_name else '(unnamed suite)'}"
                raise ValueError(
                    f"JUnit testcase at position {position} in {where} has no name "
                    "attribute; each testcase needs a name to be compared. Re-export the "
                    "results with test names or fix the XML."
                )
            owner = case.get("classname") or suite_name or ""
            case_id = f"{owner}::{name}" if owner else name
            outcome, evidence = True, None
            for tag, value in (("failure", False), ("error", None), ("skipped", None)):
                element = case.find(tag)
                if element is not None:
                    outcome = value
                    evidence = f"{tag}: {element.get('message') or (element.text or '').strip()}"
                    break
            usage.setdefault(case_id, []).append(junit_usage(case))
            cases.setdefault(case_id, {}).setdefault("passed", []).append(
                _attempt(outcome, evidence)
            )
    return {
        "identity": {"suites": sorted(name for name in names if name)},
        "headline": None,
        "cases": cases,
        "usage": usage,
        "incomplete": False,
    }


# --- recorded outputs and graders -------------------------------------------------

# Stop reasons meaning the output was cut off by a length limit, not finished.
TRUNCATION_REASONS = {"max_tokens", "length", "model_length", "max_output_tokens"}
# Inspect scorers that call a model; without a `model` option or a `grader` model
# role, Inspect grades with the model under evaluation.
MODEL_GRADED_SCORERS = ("model_graded_qa", "model_graded_fact")
# promptfoo assertion types graded by a model.
MODEL_ASSERTIONS = {
    "llm-rubric",
    "model-graded-closedqa",
    "model-graded-factuality",
    "factuality",
    "g-eval",
    "answer-relevance",
    "context-faithfulness",
    "context-recall",
    "context-relevance",
    "select-best",
}


def _digest(text: object) -> str | None:
    if text is None:
        return None
    if not isinstance(text, str):
        text = json.dumps(text, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


MAX_OUTPUT_CHARS = 20_000


def _record(
    outputs: dict, meta: dict, case_id: str, check: str, digest: str | None, checks: dict
) -> None:
    """Align an output digest with the attempt just appended, and note its verdict."""
    outputs.setdefault(case_id, {}).setdefault(check, []).append(digest)
    verdicts = meta.setdefault("verdicts", {})
    verdict = checks[check][-1]["passed"]
    if check in verdicts:
        # Two scorers of one attempt mapped to the same check name (e.g. "s/x" and
        # {"s": {"x": ...}}): keep a failure, then a missing outcome, over a pass.
        previous = verdicts[check]
        verdict = (
            False
            if False in (previous, verdict)
            else (None if None in (previous, verdict) else True)
        )
    verdicts[check] = verdict


def _output_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return value[:MAX_OUTPUT_CHARS]


def transcript_counts(messages: list, retries: object = None) -> dict:
    """Assistant turns, tool calls and messages recorded in one Inspect sample."""
    turns = calls = 0
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        if message.get("source") == "input":
            # Few-shot assistant messages from the sample input are not agent turns.
            continue
        turns += 1
        tool_calls = message.get("tool_calls")
        if isinstance(tool_calls, list):
            calls += len(tool_calls)
    counts = {"n_turns": turns, "n_tool_calls": calls, "n_messages": len(messages)}
    if isinstance(retries, list):
        counts["n_error_retries"] = len(retries)
    elif isinstance(retries, int) and not isinstance(retries, bool) and retries >= 0:
        counts["n_error_retries"] = retries
    return counts


def _inspect_output(sample: dict) -> dict:
    output = sample.get("output") if isinstance(sample.get("output"), dict) else {}
    completion = output.get("completion")
    stop = output.get("stop_reason")
    choices = output.get("choices")
    if stop is None and isinstance(choices, list) and choices and isinstance(choices[0], dict):
        stop = choices[0].get("stop_reason")
    limit = sample.get("limit")
    limit_type = limit.get("type") if isinstance(limit, dict) else None
    return {
        "output_sha256": _digest(completion) if isinstance(completion, str) else None,
        "output_text": _output_text(completion) if isinstance(completion, str) else None,
        "stop_reason": stop if isinstance(stop, str) else None,
        "truncated": stop in TRUNCATION_REASONS or limit_type == "token",
        "limit": limit_type if isinstance(limit_type, str) else None,
    }


GENERATE_KEYS = (
    "reasoning_effort",
    "reasoning_tokens",
    "max_tokens",
    "temperature",
    "reasoning_history",
)


def _generate_config(config: object) -> dict:
    """The generation settings that change behavior and cost, as recorded."""
    if not isinstance(config, dict):
        return {}
    return {key: config[key] for key in GENERATE_KEYS if config.get(key) is not None}


def _inspect_graders(spec: dict) -> dict:
    subject = spec.get("model")
    roles = spec.get("model_roles") if isinstance(spec.get("model_roles"), dict) else {}
    graders, default = set(), []
    role = roles.get("grader")
    role_model = role.get("model") if isinstance(role, dict) else role
    for scorer in spec.get("scorers") or []:
        if not isinstance(scorer, dict):
            continue
        name = str(scorer.get("name") or "")
        if not name.split("/")[-1].startswith(MODEL_GRADED_SCORERS):
            continue
        options = scorer.get("options") if isinstance(scorer.get("options"), dict) else {}
        model = options.get("model")
        if isinstance(model, list):
            graders |= {str(item) for item in model}
        elif model:
            graders.add(str(model))
        elif role_model:
            graders.add(str(role_model))
        else:
            default.append(name)
    subjects = {str(subject)} if subject else set()
    self_graded = sorted(subjects & graders)
    if default and subjects:
        self_graded = sorted(set(self_graded) | subjects)
    model_graded = sorted(
        str(scorer.get("name"))
        for scorer in spec.get("scorers") or []
        if isinstance(scorer, dict)
        and str(scorer.get("name") or "").split("/")[-1].startswith(MODEL_GRADED_SCORERS)
    )
    return {
        "subject_models": sorted(subjects),
        "grader_models": sorted(graders),
        "self_graded": self_graded,
        "default_grader_checks": default,
        "model_graded_checks": model_graded,
    }


def _promptfoo_output(row: dict) -> dict:
    response = row.get("response") if isinstance(row.get("response"), dict) else {}
    output = response.get("output")
    stop = response.get("finishReason") or response.get("finish_reason")
    return {
        "output_sha256": _digest(output),
        "output_text": _output_text(output),
        "stop_reason": stop if isinstance(stop, str) else None,
        "truncated": stop in TRUNCATION_REASONS,
        "limit": None,
    }


def _promptfoo_graders(row: dict, components: list) -> set[str]:
    found = set()
    sources = [((row.get("testCase") or {}).get("options") or {}).get("provider")]
    sources += [
        (component.get("assertion") or {}).get("provider")
        for component in components
        if isinstance(component, dict)
    ]
    for provider in sources:
        if isinstance(provider, str) and provider:
            found.add(provider)
        elif isinstance(provider, dict) and (provider.get("id") or provider.get("label")):
            found.add(str(provider.get("id") or provider.get("label")))
    return found


# --- case material ----------------------------------------------------------------

MAX_MATERIAL_CHARS = 4096


def _message_text(value: object) -> str | None:
    """Inspect input is a string or a list of chat messages with text content."""
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return None
    parts = []
    for message in value:
        if not isinstance(message, dict) or message.get("role") == "system":
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts += [
                item["text"]
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            ]
    return "\n".join(parts) or None


_CODE_ASSERTIONS = ("javascript", "python", "webhook", "ruby")


def _answer_assertion(kind: object) -> bool:
    """promptfoo assertions whose value states an expected answer or rubric.

    Negated checks (not-*) name forbidden text, and code assertions hold grader
    logic; neither is a reference answer that could leak into the harness.
    """
    kind = str(kind or "")
    return not kind.startswith("not-") and kind not in _CODE_ASSERTIONS


def _add_material(material: dict, case_id: str, role: str, text: object) -> None:
    if not isinstance(text, str) or not text.strip():
        return
    entry = {"role": role, "text": text[:MAX_MATERIAL_CHARS]}
    items = material.setdefault(case_id, [])
    if entry not in items:
        items.append(entry)


# --- comparison helpers -----------------------------------------------------------


def _is_numeric_score(value: object) -> bool:
    """True for exactly the values _inspect_passed compares with the threshold."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _has_numeric_scores(run: dict) -> bool:
    for checks in run["cases"].values():
        for attempts in checks.values():
            for attempt in attempts or []:
                if _is_numeric_score(attempt.get("value")):
                    return True
    return False


def _require_same_numeric_threshold(baseline: dict, current: dict) -> None:
    """Refuse Inspect runs whose numeric scores were judged at different thresholds.

    The Inspect loader binarizes every finite numeric score with the threshold it was
    loaded with, so unequal thresholds mean the two sides use different pass
    definitions and any regressed/improved verdict would be an artifact. Runs without
    numeric score values (letter grades, booleans) cannot be affected and are allowed.
    A run dict without a threshold key (hand-built by an API caller) skips the rule.
    """
    before, after = baseline.get("threshold"), current.get("threshold")
    if before is None or after is None or before == after:
        return
    if not (_has_numeric_scores(baseline) or _has_numeric_scores(current)):
        return
    raise ValueError(
        f"inputs are not comparable: numeric pass threshold {before!r} (baseline) != "
        f"{after!r} (current); numeric Inspect scores were judged against different "
        "pass thresholds. Load both runs with the same threshold."
    )


def _attempt(passed: bool | None, evidence: object = None, value: object = None) -> dict:
    row: dict = {"passed": passed}
    if value is not None:
        row["value"] = value
    if evidence:
        text = str(evidence)
        row["evidence"] = text[:500] + ("…" if len(text) > 500 else "")
    return row


def _tally(attempts: list | None) -> dict | None:
    if attempts is None:
        return None
    return {
        "passed": sum(item["passed"] is True for item in attempts),
        "assessed": sum(item["passed"] is not None for item in attempts),
        "attempts": len(attempts),
    }


def _measured(checks: dict) -> bool:
    """Whether any attempt of any check of one case was assessed."""
    return any(item["passed"] is not None for attempts in checks.values() for item in attempts)


def _junit_errored(attempts: list | None) -> bool:
    """Whether a JUnit testcase recorded an <error>; a skip or xfail alone is not one."""
    return any(str(item.get("evidence", "")).startswith("error: ") for item in attempts or [])


def _classify(before: dict | None, after: dict | None) -> str | None:
    if before is None:
        return "added"
    if after is None:
        # Dropping a failing check can turn a red gate green, so any removal counts.
        return "removed"
    if before["passed"] and not after["assessed"]:
        return "unassessed"
    rate = lambda tally: tally["passed"] / tally["assessed"] if tally["assessed"] else 0.0  # noqa: E731
    old, new = rate(before), rate(after)
    if new < old:
        return "regressed" if after["passed"] == 0 else "less_reliable"
    # A smaller assessed sample cannot count as unchanged or improved: missing
    # evidence must never look like progress. More attempts are never penalized.
    if after["assessed"] < before["assessed"]:
        return "less_covered"
    if new > old:
        return "improved"
    return None


def _detail(attempts: list) -> list:
    return [item for item in attempts if item["passed"] is not True] or attempts[:1]


def _wilson_interval(passed: int, assessed: int) -> tuple[float, float]:
    """95% Wilson score interval for a pass proportion. Pure stdlib, no SciPy."""
    if assessed <= 0:
        return (0.0, 1.0)
    z = _WILSON_Z
    phat = passed / assessed
    denom = 1.0 + z * z / assessed
    center = phat + z * z / (2.0 * assessed)
    margin = z * math.sqrt(phat * (1.0 - phat) / assessed + z * z / (4.0 * assessed * assessed))
    low = (center - margin) / denom
    high = (center + margin) / denom
    return (max(0.0, low), min(1.0, high))


def grading_conflicts(sides: list[tuple[list | None, list | None]]) -> int:
    """Count recorded outputs graded both passed and failed across the given attempts.

    Each side is (attempts, output digests aligned with attempts). Attempts without a
    recorded output or without an outcome are ignored.
    """
    verdicts: dict[str, set] = {}
    for attempts, digests in sides:
        if not attempts or not digests or len(digests) != len(attempts):
            continue
        for attempt, digest in zip(attempts, digests):
            if digest is not None and attempt["passed"] is not None:
                verdicts.setdefault(digest, set()).add(attempt["passed"])
    return sum(1 for seen in verdicts.values() if len(seen) > 1)


def wilson(passed: int, assessed: int) -> list[float] | None:
    """Rounded 95% Wilson interval for reports, or None without assessed attempts."""
    if not assessed:
        return None
    low, high = _wilson_interval(passed, assessed)
    return [round(low, 6), round(high, 6)]


def _within_sampling_noise(before: dict | None, after: dict | None) -> bool | None:
    """True when a change cannot be told apart from repeat-sampling variation.

    The check must show variation we actually observed: at least one side passes on
    some attempts and fails on others, and the two pass proportions have overlapping
    95% Wilson intervals at the recorded attempt count. A clean all-pass to all-fail
    swing is the strongest signal available at that count and is never marked as noise.

    Returns None when the annotation does not apply: either side is absent (added or
    removed check) or neither side records more than one attempt, so there is no
    sampling spread to reason about.
    """
    if before is None or after is None:
        return None
    if before["assessed"] <= 1 and after["assessed"] <= 1:
        return None
    observed_flaky = (0 < before["passed"] < before["assessed"]) or (
        0 < after["passed"] < after["assessed"]
    )
    if not observed_flaky:
        return False
    low_b, high_b = _wilson_interval(before["passed"], before["assessed"])
    low_a, high_a = _wilson_interval(after["passed"], after["assessed"])
    return low_b <= high_a and low_a <= high_b


def _summary(run: dict) -> dict:
    tallies = [_tally(attempts) for checks in run["cases"].values() for attempts in checks.values()]
    assessed = sum(item["assessed"] for item in tallies)
    return {
        "source": run["source"],
        "identity": run["identity"],
        "incomplete": run["incomplete"],
        "headline": run["headline"],
        "cases": len(run["cases"]),
        "checks": len(tallies),
        "check_pass_rate": {
            "name": "passed check attempts",
            "value": sum(item["passed"] for item in tallies) / assessed if assessed else None,
            "passed": sum(item["passed"] for item in tallies),
            "assessed": assessed,
            "interval_95": wilson(sum(item["passed"] for item in tallies), assessed),
        },
    }


def _interval(metric: dict) -> str:
    low, high = metric["interval_95"]
    return f"{low:.3f}–{high:.3f}"


def _metric_name(run: dict) -> str:
    return (run["headline"] or {}).get("name") or "headline (none recorded)"


def _value(metric: dict | None) -> str:
    if not metric or metric.get("value") is None:
        return "—"
    return f"{metric['value']:.4f}".rstrip("0").rstrip(".")


def _fraction(tally: dict | None) -> str:
    if tally is None:
        return "absent"
    text = f"{tally['passed']}/{tally['assessed']}"
    if tally["assessed"] != tally["attempts"]:
        text += f" ({tally['attempts'] - tally['assessed']} unassessed)"
    return text


def _inline_code_text(value: object) -> str:
    """Make an untrusted value safe inside one Markdown inline code span on one line.

    Pipes are escaped for table rows, backticks become apostrophes so they cannot
    close the span, and every CommonMark line ending (CRLF, CR, LF) becomes a space
    so the value cannot start a new line such as a fake verdict heading. Only the
    rendered text changes; result dicts and diff.json keep the raw value.
    """
    return (
        str(value)
        .replace("|", "\\|")
        .replace("`", "'")
        .replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )


# CommonMark punctuation that can open emphasis, links, raw HTML, code spans or table
# cells inside a line. Backslash-escaping any ASCII punctuation is always literal.
_MARKDOWN_PUNCTUATION = set("\\`*_[]<>|!#~&")


def markdown_text(value: object) -> str:
    """Keep prose on one Markdown line and escape structural punctuation.

    Line endings (CRLF, CR, LF) become spaces so the text cannot start a heading or
    verdict line, and punctuation is backslash-escaped so it cannot open raw HTML,
    explicit links, emphasis or table cells. Code spans already in the text (from
    _cell) are kept. It does not stop GFM from autolinking a bare URL or address, so
    user-controlled fragments must be wrapped with _cell where the message is built.
    Only rendered text changes.
    """
    text = str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    # Code spans made by _cell (no backtick inside, pipes already escaped) are kept as
    # they are; everything outside them is escaped.
    parts = re.split(r"(`[^`]*`)", text)
    return "".join(
        part
        if index % 2
        else "".join("\\" + ch if ch in _MARKDOWN_PUNCTUATION else ch for ch in part)
        for index, part in enumerate(parts)
    )


def _cell(text: str) -> str:
    return "`" + _inline_code_text(text) + "`"


# The "Why the gate failed" section: one row per blocking change with its smallest
# recorded example. It only explains the gate; it never changes which rows block.
_EXPLAIN_MAX_CHARS = 120
_NO_ATTEMPT_DETAIL = "no attempt detail recorded"
_HEX_DIGEST = re.compile(r"[0-9a-f]{12,}")


def _clip(value: object) -> str:
    text = str(value)
    if len(text) > _EXPLAIN_MAX_CHARS:
        return text[:_EXPLAIN_MAX_CHARS] + "…"
    return text


def _attempt_parts(entry: object) -> tuple | None:
    """(value, evidence) of one recorded attempt, each clipped or None; None if neither."""
    if not isinstance(entry, dict):
        return None
    value = _clip(entry["value"]) if entry.get("value") is not None else None
    evidence = _clip(entry["evidence"]) if entry.get("evidence") not in (None, "") else None
    if value is None and evidence is None:
        return None
    return value, evidence


def _attempt_markdown_parts(value: str | None, evidence: str | None) -> str:
    parts = []
    if value is not None:
        parts.append("value " + _cell(value))
    if evidence is not None:
        parts.append("evidence " + _cell(evidence))
    return " · ".join(parts)


def _attempt_text(entry: object) -> str | None:
    """'value V · evidence E' for one recorded attempt; absent parts are left out."""
    parts = _attempt_parts(entry)
    return _attempt_markdown_parts(*parts) if parts else None


def _first_attempt(detail: object, failing: bool) -> dict | None:
    if not isinstance(detail, list):
        return None
    for entry in detail:
        if isinstance(entry, dict) and not (failing and entry.get("passed") is True):
            return entry
    return None


_REMOVED_PREFIX = "not recorded in the current run; baseline: "


def _attempt_record(row: dict) -> dict:
    """Unescaped parts of the smallest recorded example for one blocking row.

    Returns {prefix, value, evidence, text}: text is set when no value/evidence pair
    is shown. Malformed or missing detail falls back to text and never raises.
    """
    kind = row.get("kind")
    prefix = None
    text = None
    parts = None
    if kind == "removed":
        prefix = _REMOVED_PREFIX
        parts = _attempt_parts(_first_attempt(row.get("baseline_detail"), failing=False))
    elif kind == "less_covered":
        text = _NO_ATTEMPT_DETAIL
        before, after = row.get("baseline"), row.get("current")
        if isinstance(before, dict) and isinstance(after, dict):
            old, new = before.get("assessed"), after.get("assessed")
            if isinstance(old, int) and isinstance(new, int):
                text = f"assessed {new} of {old} baseline attempts"
    else:
        parts = _attempt_parts(_first_attempt(row.get("current_detail"), failing=True))
    if text is None and parts is None:
        text = _NO_ATTEMPT_DETAIL
    value, evidence = parts if parts else (None, None)
    return {"prefix": prefix, "value": value, "evidence": evidence, "text": text}


def _attempt_markdown(record: dict) -> str:
    body = (
        record["text"]
        if record["text"] is not None
        else _attempt_markdown_parts(record["value"], record["evidence"])
    )
    return (record["prefix"] or "") + body


def _failing_attempt(row: dict) -> str:
    """The smallest recorded example that explains why one blocking row fails."""
    return _attempt_markdown(_attempt_record(row))


def _provenance_parts(result: dict) -> list | None:
    """(label, name, digest prefix) for both inputs, or None when either was not recorded."""
    parts = []
    for label in ("baseline", "current"):
        summary = result.get(label)
        source = summary.get("source") if isinstance(summary, dict) else None
        if not isinstance(source, dict):
            return None
        name, digest = source.get("name"), source.get("sha256")
        if not (isinstance(name, str) and name and isinstance(digest, str)):
            return None
        if not _HEX_DIGEST.fullmatch(digest):
            return None
        parts.append((label, name, digest[:12]))
    return parts


def _provenance_line(result: dict) -> str | None:
    """Digest prefixes of both inputs, or None when either digest was not recorded."""
    parts = _provenance_parts(result)
    if parts is None:
        return None
    return "Inputs: " + ", ".join(
        f"{label} {_cell(name)} sha256 `{prefix}`" for label, name, prefix in parts
    )


_THRESHOLD_SENTENCE = (
    "Numeric scores pass at threshold {}; categorical verdicts use the source tool's pass mark."
)


def _threshold_text(result: dict) -> str:
    """The numeric pass threshold as the headline formats it, or '—' when unusable."""
    threshold = result.get("numeric_pass_threshold")
    numeric = isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
    return _value({"value": threshold}) if numeric and math.isfinite(threshold) else "—"


def _blocking_rows(result: dict) -> list:
    """Unescaped parts of each blocking change, shared by summary.md and index.html."""
    rows = []
    for row in result.get("changes") or []:
        if not (isinstance(row, dict) and row.get("kind") in BLOCKING):
            continue
        finding = row["kind"].replace("_", " ")
        if row.get("within_sampling_noise") is True:
            finding += " (within noise)"
        rows.append(
            {
                "finding": finding,
                "case_id": row.get("case_id"),
                "check": row.get("check"),
                "baseline": row.get("baseline"),
                "current": row.get("current"),
                "attempt": _attempt_record(row),
            }
        )
    return rows


def _blocking_html(result: dict, esc, table, tone) -> str:
    """The index.html 'Why the gate failed' section, or '' when no change blocks."""
    rows = _blocking_rows(result)
    if not rows:
        return ""
    cells = []
    for row in rows:
        attempt = row["attempt"]
        if attempt["text"] is not None:
            shown = esc(attempt["text"])
        else:
            parts = []
            if attempt["value"] is not None:
                parts.append(f"value <code>{esc(attempt['value'])}</code>")
            if attempt["evidence"] is not None:
                parts.append(f"evidence <code>{esc(attempt['evidence'])}</code>")
            shown = " · ".join(parts)
        cells.append(
            [
                tone(row["finding"], "bad"),
                f"<code>{esc(row['case_id'])}</code> / <code>{esc(row['check'])}</code>",
                esc(_fraction(row["baseline"])),
                esc(_fraction(row["current"])),
                esc(attempt["prefix"] or "") + shown,
            ]
        )
    out = (
        "<h2>Why the gate failed</h2><p>"
        + esc(_THRESHOLD_SENTENCE.format(_threshold_text(result)))
        + "</p>"
        + table(
            "Why the gate failed",
            ["Finding", "Case / check", "Baseline", "Current", "Failing attempt"],
            cells,
        )
    )
    provenance = _provenance_parts(result)
    if provenance:
        out += (
            '<p class="metadata">Inputs: '
            + ", ".join(
                f"{esc(label)} <code>{esc(name)}</code> sha256 <code>{esc(prefix)}</code>"
                for label, name, prefix in provenance
            )
            + "</p>"
        )
    return out


def _blocking_markdown(result: dict, limit: int) -> list:
    """Lines explaining each blocking change, or [] so other summaries stay unchanged."""
    rows = _blocking_rows(result)
    if not rows:
        return []
    lines = [
        "#### Why the gate failed",
        "",
        _THRESHOLD_SENTENCE.format(_threshold_text(result)),
        "",
        "| Finding | Case / check | Baseline | Current | Failing attempt |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for row in rows[:limit]:
        # Case and check share one cell: together they name the finding, and the row
        # never repeats the changes table's standalone case cell.
        lines.append(
            f"| {row['finding']} | {_cell(row['case_id'])} / {_cell(row['check'])} | "
            f"{_fraction(row['baseline'])} | {_fraction(row['current'])} | "
            f"{_attempt_markdown(row['attempt'])} |"
        )
    if len(rows) > limit:
        lines.append(f"\n{len(rows) - limit} more blocking finding(s) are in `diff.json`.")
    provenance = _provenance_line(result)
    if provenance:
        lines += ["", provenance]
    lines.append("")
    return lines
