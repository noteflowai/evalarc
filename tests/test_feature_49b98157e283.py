"""A promptfoo result row whose vars is not a JSON object is malformed input (exit 2)."""

import json
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import diff, load_results

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/results-diff"


def _current():
    return json.loads((EXAMPLES / "promptfoo/current.json").read_text())


def _with_vars(tmp_path, value, name="bad-vars.json"):
    document = _current()
    document["results"]["results"][0]["vars"] = value
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


@pytest.mark.parametrize("value,kind", [(["x"], "array"), ("x", "string")])
def test_non_object_vars_names_the_field_and_type(tmp_path, value, kind):
    path = _with_vars(tmp_path, value)
    with pytest.raises(ValueError) as caught:
        load_results(path)
    message = str(caught.value)
    assert "results.results[0].vars" in message
    assert kind in message
    assert "must be an object" in message


def test_numeric_vars_is_malformed_input(tmp_path):
    with pytest.raises(ValueError) as caught:
        load_results(_with_vars(tmp_path, 5))
    assert "results.results[0].vars" in str(caught.value)


def test_later_row_is_named_by_its_position(tmp_path):
    document = _current()
    rows = document["results"]["results"]
    rows[-1]["vars"] = ["x"]
    path = tmp_path / "late.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError) as caught:
        load_results(path)
    assert f"results.results[{len(rows) - 1}].vars" in str(caught.value)


def test_cli_diff_exits_2_and_prints_the_field(tmp_path, capsys):
    bad = _with_vars(tmp_path, ["x"])
    output = tmp_path / "review"
    code = main(
        [
            "diff",
            str(EXAMPLES / "promptfoo/baseline.json"),
            str(bad),
            "--output",
            str(output),
        ]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "results.results[0].vars" in err
    assert "AttributeError" not in err
    assert not (output / "diff.json").exists()


@pytest.mark.parametrize("mode", ["removed", "null", "empty-object", "empty-array"])
def test_absent_or_empty_vars_still_loads(tmp_path, mode):
    document = _current()
    for row in document["results"]["results"]:
        if mode == "removed":
            row.pop("vars", None)
        else:
            row["vars"] = {"null": None, "empty-object": {}, "empty-array": []}[mode]
    path = tmp_path / f"{mode}.json"
    path.write_text(json.dumps(document))
    loaded = load_results(path)
    assert loaded["format"] == "promptfoo"
    assert loaded["cases"]


def test_valid_promptfoo_example_is_unchanged():
    path = EXAMPLES / "promptfoo/current.json"
    result = diff(load_results(path), load_results(path))
    assert result["gate_passed"] and not result["changes"]
    swapped = diff(load_results(EXAMPLES / "promptfoo/baseline.json"), load_results(path))
    assert sorted(row["kind"] for row in swapped["changes"]) == [
        "improved",
        "improved",
        "regressed",
        "regressed",
    ]


def test_ci_gate_docs_list_non_object_vars_as_exit_2():
    # Markdown wraps lines freely; compare on collapsed whitespace so a line break
    # inside the phrase does not hide it. The phrase itself must match exactly.
    text = " ".join((ROOT / "docs/ci-gate.md").read_text().split())
    assert "whose \u0060vars\u0060 is not an object" in text
