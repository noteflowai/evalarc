import json
from pathlib import Path

from evalarc.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/results-diff"


def test_cli_reports_a_non_object_eval_config_and_exits_2(tmp_path, capsys):
    document = json.loads((EXAMPLES / "inspect/current.json").read_text())
    document["eval"]["config"] = ["x"]
    broken = tmp_path / "broken-current.json"
    broken.write_text(json.dumps(document))
    code = main(["diff", str(EXAMPLES / "inspect/baseline.json"), str(broken)])
    assert code == 2
    err = capsys.readouterr().err
    assert "Inspect log field eval.config must be an object (got array)" in err
    assert "inspect log dump" in err
    assert "Traceback" not in err
