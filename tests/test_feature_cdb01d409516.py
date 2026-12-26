"""A promptfoo result row whose provider is not a string or an object is named, not a crash.

The fixtures are synthetic edits of the repository's promptfoo example
(examples/results-diff/promptfoo/current.json).
"""

import copy
import json
from pathlib import Path

import pytest

from evalarc.results_diff import diff, load_results

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/results-diff/promptfoo/current.json"


def _document():
    return json.loads(EXAMPLE.read_text())


def _write(tmp_path, document, name="edited-current.json"):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


def _label(row):
    return repr(row["testCase"]["description"])


@pytest.mark.parametrize(
    "value,type_word",
    [(["echo"], "array"), (5, "number"), (True, "boolean")],
)
def test_malformed_provider_names_the_field_type_and_test(tmp_path, value, type_word):
    document = _document()
    row = document["results"]["results"][0]
    row["provider"] = value
    with pytest.raises(ValueError) as caught:
        load_results(_write(tmp_path, document))
    message = str(caught.value)
    assert "results.results[0].provider" in message
    assert "must be a string or an object" in message
    assert f"got {type_word}" in message
    assert f"(test {_label(row)})" in message
    assert "Re-export with promptfoo eval --output" in message


def test_only_the_malformed_row_is_reported(tmp_path):
    document = _document()
    row = document["results"]["results"][1]
    row["provider"] = ["echo"]
    with pytest.raises(ValueError) as caught:
        load_results(_write(tmp_path, document))
    message = str(caught.value)
    assert "results.results[1].provider" in message
    assert "results.results[0].provider" not in message
    assert f"(test {_label(row)})" in message


@pytest.mark.parametrize("provider", ["echo", {"id": "echo", "label": "echo"}])
def test_string_and_object_providers_still_load(tmp_path, provider):
    document = _document()
    for row in document["results"]["results"]:
        row["provider"] = copy.deepcopy(provider)
    loaded = load_results(_write(tmp_path, document))
    assert diff(loaded, loaded)["baseline"]["identity"]["providers"] == ["echo"]


def test_falsy_providers_count_as_absent(tmp_path):
    document = _document()
    falsy = [None, "", 0, []]
    for index, row in enumerate(document["results"]["results"]):
        row["provider"] = falsy[index % len(falsy)]
    loaded = load_results(_write(tmp_path, document))
    assert diff(loaded, loaded)["baseline"]["identity"]["providers"] == ["provider"]
