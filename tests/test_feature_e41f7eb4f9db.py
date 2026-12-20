"""A promptfoo output whose top-level config is not an object is unusable evidence.

All inputs are synthetic edits of the bundled examples/results-diff/promptfoo files.
"""

import copy
import json
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import diff, load_results

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/results-diff/promptfoo"
CURRENT = EXAMPLES / "current.json"
BASELINE = EXAMPLES / "baseline.json"


def _document():
    return json.loads(CURRENT.read_text())


def _write(path, document):
    path.write_text(json.dumps(document))
    return path


def _with_config(tmp_path, value, missing=False):
    document = _document()
    if missing:
        document.pop("config", None)
    else:
        document["config"] = copy.deepcopy(value)
    return _write(tmp_path / "edited.json", document)


MALFORMED = [
    ("promptfooconfig.yaml", "string"),
    (["promptfooconfig.yaml"], "array"),
    (3, "number"),
]


@pytest.mark.parametrize("value,kind", MALFORMED)
def test_malformed_config_names_the_field_and_type(tmp_path, value, kind):
    path = _with_config(tmp_path, value)
    with pytest.raises(ValueError) as caught:
        load_results(path)
    message = str(caught.value)
    assert f"promptfoo output field config must be an object (got {kind})" in message
    assert "Re-export with promptfoo eval --output" in message


@pytest.mark.parametrize("value,kind", MALFORMED)
def test_cli_exits_2_with_the_named_field(tmp_path, capsys, value, kind):
    path = _with_config(tmp_path, value)
    review = tmp_path / "review"
    code = main(["diff", str(BASELINE), str(path), "--output", str(review)])
    assert code == 2
    err = capsys.readouterr().err
    assert f"evalarc: promptfoo output field config must be an object (got {kind})" in err
    assert not (review / "diff.json").exists()


@pytest.mark.parametrize("value", [None, {}, [], "", 0, False, "MISSING"])
def test_falsy_config_still_means_no_config(tmp_path, value):
    path = _with_config(tmp_path, value, missing=value == "MISSING")
    loaded = load_results(path)
    assert loaded["cases"] == load_results(CURRENT)["cases"]
    result = diff(load_results(CURRENT), loaded)
    assert result["current"]["identity"]["description"] is None


def test_object_config_keeps_its_description(tmp_path):
    path = _with_config(tmp_path, {"description": "refund policy run"})
    loaded = load_results(path)
    assert loaded["cases"] == load_results(CURRENT)["cases"]
    result = diff(load_results(CURRENT), loaded)
    assert result["current"]["identity"]["description"] == "refund policy run"


def test_unedited_example_still_passes_against_itself(capsys):
    assert main(["diff", str(CURRENT), str(CURRENT), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["gate_passed"] and result["counts"]["unchanged"] == 7


def test_row_error_is_reported_before_config_error(tmp_path):
    document = _document()
    document["results"]["results"][0]["vars"] = ["not", "a", "mapping"]
    document["config"] = "promptfooconfig.yaml"
    path = _write(tmp_path / "both.json", document)
    with pytest.raises(ValueError) as caught:
        load_results(path)
    message = str(caught.value)
    assert "results.results[0].vars must be an object (got array)" in message
    assert "field config must be" not in message
