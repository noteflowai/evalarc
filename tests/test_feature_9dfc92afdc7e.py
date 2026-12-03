import json
from pathlib import Path

import pytest

from evalarc.results_diff import _json_type, diff, load_results

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/results-diff"
SOURCE = EXAMPLES / "promptfoo/current.json"
FIELD = "results.results[0].gradingResult.componentResults"


def example():
    return json.loads(SOURCE.read_text())


def first_row(document):
    return document["results"]["results"][0]


def write(tmp_path, document):
    path = tmp_path / "edited.json"
    path.write_text(json.dumps(document))
    return path


def load_error(tmp_path, document):
    path = write(tmp_path, document)
    # Only ValueError is caught: an AttributeError or TypeError fails the test.
    with pytest.raises(ValueError) as caught:
        load_results(path)
    return str(caught.value)


def assert_named(message, field, expected, value, row):
    assert f"{field} must be {expected} (got {_json_type(value)})" in message
    description = (row.get("testCase") or {}).get("description")
    if description:
        assert description in message
    assert "Re-export with promptfoo eval --output" in message


def added_checks(tmp_path, document):
    result = diff(load_results(SOURCE), load_results(write(tmp_path, document)))
    return {row["check"] for row in result["changes"] if row["kind"] == "added"}


@pytest.mark.parametrize("value", [{"pass": True}, "icontains", 5, True])
def test_container_that_is_not_an_array_is_named(tmp_path, value):
    document = example()
    row = first_row(document)
    row["gradingResult"]["componentResults"] = value
    message = load_error(tmp_path, document)
    assert_named(message, FIELD, "an array", value, row)


def test_provider_error_row_no_longer_ignores_a_malformed_container(tmp_path):
    document = example()
    row = first_row(document)
    row["failureReason"] = 2
    row["testCase"]["assert"] = [{"type": "icontains", "value": "refund"}]
    row["gradingResult"]["componentResults"] = {"pass": True}
    message = load_error(tmp_path, document)
    assert_named(message, FIELD, "an array", {"pass": True}, row)


@pytest.mark.parametrize("value", ["passed", 3, None, [{"pass": True}]])
def test_entry_that_is_not_an_object_is_named(tmp_path, value):
    document = example()
    row = first_row(document)
    components = row["gradingResult"]["componentResults"]
    components.append(value)
    message = load_error(tmp_path, document)
    assert_named(message, f"{FIELD}[{len(components) - 1}]", "an object", value, row)


@pytest.mark.parametrize("value", ["icontains", [{"type": "icontains"}]])
def test_entry_assertion_that_is_not_an_object_is_named(tmp_path, value):
    document = example()
    row = first_row(document)
    row["gradingResult"]["componentResults"][0]["assertion"] = value
    message = load_error(tmp_path, document)
    assert_named(message, f"{FIELD}[0].assertion", "an object", value, row)


def test_null_entry_assertion_still_loads_as_assertion_check(tmp_path):
    document = example()
    first_row(document)["gradingResult"]["componentResults"][0]["assertion"] = None
    assert "assertion" in added_checks(tmp_path, document)


@pytest.mark.parametrize("value", [None, []])
def test_empty_container_still_records_the_success_check(tmp_path, value):
    document = example()
    first_row(document)["gradingResult"]["componentResults"] = value
    assert "success" in added_checks(tmp_path, document)


def test_unmodified_example_still_passes_against_itself():
    result = diff(load_results(SOURCE), load_results(SOURCE))
    assert result["gate_passed"] and not result["changes"]
