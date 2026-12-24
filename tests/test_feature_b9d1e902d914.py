import json
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import load_results

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/results-diff/promptfoo"
MISSING = object()


def broken_copy(tmp_path, value, name="current.json", **row_changes):
    document = json.loads((EXAMPLES / "current.json").read_text())
    row = document["results"]["results"][0]
    if not isinstance(row.get("testCase"), dict):
        row["testCase"] = {}
    if value is MISSING:
        row["testCase"].pop("options", None)
    else:
        row["testCase"]["options"] = value
    row.update(row_changes)
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


@pytest.mark.parametrize(
    "value,kind",
    [("x", "string"), (3, "number"), (True, "boolean"), (["p"], "array")],
)
def test_non_object_options_raise_a_named_error(tmp_path, value, kind):
    with pytest.raises(ValueError) as caught:
        load_results(broken_copy(tmp_path, value))
    message = str(caught.value)
    assert "results.results[0].testCase.options" in message
    assert "must be an object" in message
    assert f"got {kind}" in message
    assert "(test " in message
    assert "promptfoo eval --output" in message
    if value == "x":
        assert "'x'" not in message


@pytest.mark.parametrize("value", ["", [], 0, False])
def test_falsy_options_load_like_missing_options(tmp_path, value):
    expected = load_results(broken_copy(tmp_path, MISSING, name="missing.json"))
    loaded = load_results(broken_copy(tmp_path, value, name="falsy.json"))
    for key in ("cases", "headline", "identity", "graders"):
        assert loaded[key] == expected[key]


def test_object_options_provider_is_recorded_as_grader(tmp_path):
    loaded = load_results(broken_copy(tmp_path, {"provider": "openai:gpt-x"}))
    assert "openai:gpt-x" in loaded["graders"]["grader_models"]


def test_cli_exits_2_without_traceback_or_report(tmp_path, capsys):
    broken = broken_copy(tmp_path, "x")
    output = tmp_path / "review"
    code = main(["diff", str(EXAMPLES / "baseline.json"), str(broken), "--output", str(output)])
    assert code == 2
    err = capsys.readouterr().err
    assert "results.results[0].testCase.options" in err
    assert "Traceback" not in err
    assert not output.exists()


def test_earlier_row_errors_are_still_reported_first(tmp_path):
    path = broken_copy(tmp_path, "x", gradingResult="bad")
    with pytest.raises(ValueError) as caught:
        load_results(path)
    message = str(caught.value)
    assert "results.results[0].gradingResult" in message
    assert "testCase.options" not in message
