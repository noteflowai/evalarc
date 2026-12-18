import json
import zipfile
from pathlib import Path

import pytest

from evalarc.cli import main
from evalarc.results_diff import load_results

INSPECT = Path(__file__).resolve().parents[1] / "examples/results-diff/inspect"
MESSAGE = (
    "Inspect log field results.scores[0].metrics must be an object (got {}): "
    "the headline score cannot be read. Re-export the log from Inspect "
    "(inspect log dump) instead of editing it."
)


def _current():
    return json.loads((INSPECT / "current.json").read_text())


def _with_metrics(metrics):
    document = _current()
    document["results"].pop("headline", None)
    document["results"]["scores"][0]["metrics"] = metrics
    return document


def _write(path, document):
    path.write_text(json.dumps(document))
    return path


def test_cli_names_array_metrics_and_writes_no_report(tmp_path, capsys):
    document = _current()
    first_key = next(iter(document["results"]["scores"][0]["metrics"]))
    broken = _write(tmp_path / "broken-current.json", _with_metrics([first_key]))
    out = tmp_path / "review"
    code = main(["diff", str(INSPECT / "baseline.json"), str(broken), "--output", str(out)])
    assert code == 2
    assert MESSAGE.format("array") in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    "metrics,kind",
    [(5, "number"), (True, "boolean"), ("accuracy", "string"), ([5], "array"), ([0], "array")],
)
def test_unreadable_metrics_raise_a_named_error(tmp_path, metrics, kind):
    path = _write(tmp_path / "current.json", _with_metrics(metrics))
    with pytest.raises(ValueError) as info:
        load_results(path)
    assert str(info.value) == MESSAGE.format(kind)


def test_eval_archive_reports_the_same_error(tmp_path):
    document = _with_metrics([5])
    samples = document.pop("samples")
    archive = tmp_path / "current.eval"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
        output.writestr("header.json", json.dumps(document))
        for sample in samples:
            output.writestr(
                f"samples/{sample['id']}_epoch_{sample['epoch']}.json", json.dumps(sample)
            )
    with pytest.raises(ValueError) as info:
        load_results(archive)
    assert str(info.value) == MESSAGE.format("array")


def test_example_logs_keep_their_headlines():
    assert load_results(INSPECT / "baseline.json")["headline"] == {
        "name": "match accuracy",
        "value": 0.625,
    }
    assert load_results(INSPECT / "current.json")["headline"] == {
        "name": "match accuracy",
        "value": 0.8125,
    }


@pytest.mark.parametrize("metrics", [0, False, "", []])
def test_falsy_metrics_still_count_as_absent(tmp_path, metrics):
    empty = load_results(_write(tmp_path / "empty.json", _with_metrics({})))
    falsy = load_results(_write(tmp_path / "falsy.json", _with_metrics(metrics)))
    assert falsy["headline"] == empty["headline"]
    assert falsy["cases"] == empty["cases"]


def test_array_metrics_without_the_wanted_metric_still_load(tmp_path):
    document = _current()
    name = document["results"]["scores"][0]["name"]
    document["results"]["headline"] = {"score": name, "metric": "accuracy"}
    document["results"]["scores"] = [{"name": name, "metrics": ["x"]}]
    loaded = load_results(_write(tmp_path / "current.json", document))
    assert loaded["headline"] is None


def test_array_metrics_with_an_object_entry_still_give_a_headline(tmp_path):
    document = _with_metrics([1, {"value": 0.5}])
    name = document["results"]["scores"][0]["name"]
    loaded = load_results(_write(tmp_path / "current.json", document))
    assert loaded["headline"] == {"name": f"{name} 1", "value": 0.5}


def test_sample_scores_error_is_reported_first(tmp_path):
    document = _with_metrics([5])
    document["samples"][0]["scores"] = ["x"]
    with pytest.raises(ValueError) as info:
        load_results(_write(tmp_path / "current.json", document))
    assert "has scores of type array" in str(info.value)
    assert "metrics" not in str(info.value)


def test_headline_marker_error_is_reported_first(tmp_path):
    document = _with_metrics(5)
    document["results"]["headline"] = ["x"]
    with pytest.raises(ValueError) as info:
        load_results(_write(tmp_path / "current.json", document))
    assert "results.headline must be an object (got array)" in str(info.value)
