"""promptfoo rows, testCase and gradingResult that are not objects exit 2 with a named field.

Inputs are synthetic edits of the recorded promptfoo example.
"""

import json
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import _shown_id, _test_label, load_results

CURRENT = Path(__file__).resolve().parents[1] / "examples/results-diff/promptfoo/current.json"


def _document():
    return json.loads(CURRENT.read_text())


def _edited(tmp_path, name, edit):
    document = _document()
    keys = sorted(document)
    edit(document["results"]["results"])
    assert sorted(document) == keys
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


def _set(index, field, value):
    def edit(rows):
        if field is None:
            rows[index] = value
        else:
            rows[index][field] = value

    return edit


CASES = [
    (
        "row.json",
        _set(1, None, "not a row"),
        "results.results[1] must be an object (got string)",
    ),
    (
        "testcase.json",
        _set(0, "testCase", ["x"]),
        "results.results[0].testCase must be an object (got array)",
    ),
    (
        "grading.json",
        _set(0, "gradingResult", "x"),
        "results.results[0].gradingResult must be an object (got string)",
    ),
]


@pytest.mark.parametrize("name,edit,expected", CASES)
def test_malformed_promptfoo_row_names_the_field(tmp_path, name, edit, expected):
    with pytest.raises(ValueError) as caught:
        load_results(_edited(tmp_path, name, edit))
    message = str(caught.value)
    assert expected in message
    assert "Re-export with promptfoo eval --output" in message


def test_only_the_grading_message_names_the_test(tmp_path):
    label = _shown_id(_test_label(_document()["results"]["results"][0]))
    messages = {}
    for name, edit, _ in CASES:
        with pytest.raises(ValueError) as caught:
            load_results(_edited(tmp_path, name, edit))
        messages[name] = str(caught.value)
    assert f"(test {label})" in messages["grading.json"]
    assert "(test" not in messages["row.json"]
    assert "(test" not in messages["testcase.json"]


def test_cli_exits_2_and_names_the_field(tmp_path, capsys):
    broken = _edited(tmp_path, "grading.json", _set(0, "gradingResult", "x"))
    assert main(["diff", str(CURRENT), str(broken)]) == 2
    err = capsys.readouterr().err
    assert "promptfoo output field results.results[0].gradingResult" in err
    assert "has no attribute" not in err
    assert "Traceback" not in err


def test_null_and_empty_fields_still_count_as_absent(tmp_path, capsys):
    def edit(rows):
        rows[0]["gradingResult"] = None
        rows[1]["testCase"] = {}

    run = load_results(_edited(tmp_path, "absent.json", edit))
    assert run["format"] == "promptfoo"
    assert main(["diff", str(CURRENT), str(CURRENT), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["unchanged"] == 7
