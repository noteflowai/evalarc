"""A non-object eval.config in an Inspect log is named instead of crashing the loader."""

import json
import zipfile
from pathlib import Path

import pytest

from evalarc.results_diff import load_results

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/results-diff"
SOURCE = EXAMPLES / "inspect/current.json"
_REMOVE = object()


def _document():
    return json.loads(SOURCE.read_text())


def _write(tmp_path, document, name="current.json"):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path


def _assert_named(message, kind):
    assert "eval.config" in message
    assert "must be an object" in message
    assert f"(got {kind})" in message
    assert "inspect log dump" in message


@pytest.mark.parametrize(
    "config,kind",
    [(["x"], "array"), ("x", "string"), (3, "number"), (True, "boolean")],
)
def test_non_object_config_raises_a_named_error(tmp_path, config, kind):
    document = _document()
    document["eval"]["config"] = config
    path = _write(tmp_path, document)
    with pytest.raises(ValueError) as caught:
        load_results(path)
    _assert_named(str(caught.value), kind)


@pytest.mark.parametrize("config", [_REMOVE, None, {}, [], "", 0, False])
def test_absent_or_falsy_config_still_loads_unchanged(tmp_path, config):
    reference = load_results(SOURCE)
    document = _document()
    if config is _REMOVE:
        document["eval"].pop("config", None)
    else:
        document["eval"]["config"] = config
    loaded = load_results(_write(tmp_path, document))
    assert loaded["cases"] == reference["cases"]
    assert loaded["headline"] == reference["headline"]
    assert loaded["identity"]["epochs"] is None


def test_object_config_keeps_its_epochs(tmp_path):
    document = _document()
    document["eval"]["config"] = {"epochs": 2}
    loaded = load_results(_write(tmp_path, document))
    assert loaded["identity"]["epochs"] == 2


def test_eval_archive_header_with_array_config_raises_the_named_error(tmp_path):
    document = _document()
    document["eval"]["config"] = ["x"]
    samples = document.pop("samples")
    archive = tmp_path / "current.eval"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
        output.writestr("header.json", json.dumps(document))
        for sample in samples:
            output.writestr(
                f"samples/{sample['id']}_epoch_{sample['epoch']}.json", json.dumps(sample)
            )
    with pytest.raises(ValueError) as caught:
        load_results(archive)
    _assert_named(str(caught.value), "array")
