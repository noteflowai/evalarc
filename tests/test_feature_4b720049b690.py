import json
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import _promptfoo, diff, load_results

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/results-diff/promptfoo/current.json"


def with_stats(stats):
    document = json.loads(EXAMPLE.read_text())
    document["results"]["stats"] = stats
    return document


def without_stats():
    document = json.loads(EXAMPLE.read_text())
    document["results"].pop("stats", None)
    return document


def save(tmp_path, name, document):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


@pytest.mark.parametrize(
    "stats,kind", [([1], "array"), ("3", "string"), (7, "number"), (True, "boolean")]
)
def test_stats_that_is_not_an_object_names_the_field(stats, kind):
    with pytest.raises(ValueError) as error:
        _promptfoo(with_stats(stats))
    message = str(error.value)
    assert f"results.stats must be an object (got {kind})" in message
    assert "pass-rate headline cannot be read" in message
    assert "Re-export with promptfoo eval --output" in message


@pytest.mark.parametrize("field", ["successes", "failures", "errors"])
@pytest.mark.parametrize(
    "value,kind",
    [
        ("3", "string"),
        (True, "boolean"),
        (-1, "number"),
        (1.5, "number"),
        ({"n": 1}, "object"),
        ([2], "array"),
    ],
)
def test_bad_count_names_the_field(field, value, kind):
    stats = {"successes": 3, "failures": 1, "errors": 0}
    stats[field] = value
    with pytest.raises(ValueError) as error:
        _promptfoo(with_stats(stats))
    assert f"results.stats.{field} must be a non-negative integer (got {kind})" in str(error.value)


@pytest.mark.parametrize(
    "stats",
    [
        None,
        {},
        [],
        "",
        0,
        False,
        {"successes": None, "failures": None},
        {"tokenUsage": {"total": 5}},
    ],
)
def test_absent_stats_or_counts_give_no_headline(tmp_path, stats):
    path = save(tmp_path, "run.json", with_stats(stats))
    result = diff(load_results(path), load_results(path))
    assert result["baseline"]["headline"] is None


def test_missing_stats_key_gives_no_headline(tmp_path):
    path = save(tmp_path, "run.json", without_stats())
    assert diff(load_results(path), load_results(path))["baseline"]["headline"] is None


def test_valid_counts_keep_the_headline_and_cases(tmp_path):
    original = save(tmp_path, "original.json", without_stats())
    counted = save(
        tmp_path,
        "counted.json",
        with_stats({"successes": 3, "failures": 1, "tokenUsage": {"total": 12}}),
    )
    result = diff(load_results(original), load_results(counted))
    assert result["current"]["headline"] == {"name": "promptfoo pass rate", "value": 0.75}
    assert load_results(counted)["cases"] == load_results(original)["cases"]


def test_cli_exits_2_with_the_field_name(tmp_path, capsys):
    baseline = save(tmp_path, "baseline.json", with_stats([1]))
    assert main(["diff", str(baseline), str(EXAMPLE)]) == 2
    err = capsys.readouterr().err
    assert "results.stats must be an object (got array)" in err
    assert "Traceback" not in err
