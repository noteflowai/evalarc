"""JUnit testcases placed directly under a <testsuites> root are compared.

All XML here is synthetic.
"""

import json

from evalarc.cli import main
from evalarc.results_diff import diff, load_results

STABLE = '<testsuite name="unit"><testcase classname="pkg" name="stable"/></testsuite>'
OUTCOMES = (
    '<testcase classname="pkg" name="ok" time="0.5"/>'
    '<testcase name="fails"><failure message="wrong total"/></testcase>'
    '<testcase name="errors"><error>boom</error></testcase>'
    '<testcase classname="" name="skips"><skipped message="later"/></testcase>'
)


def report(path, body):
    path.write_text(f'<testsuites name="whole report">{body}</testsuites>')
    return path


def test_cli_gate_fails_on_a_root_level_regression(tmp_path, capsys):
    passing = '<testcase classname="pkg" name="refund"/>'
    failing = '<testcase classname="pkg" name="refund"><failure message="paid twice"/></testcase>'
    baseline = report(tmp_path / "baseline.xml", passing + STABLE)
    current = report(tmp_path / "current.xml", failing + STABLE)

    assert main(["diff", str(baseline), str(current), "--json"]) == 1

    result = json.loads(capsys.readouterr().out)
    assert not result["gate_passed"]
    assert [(row["kind"], row["case_id"]) for row in result["changes"]] == [
        ("regressed", "pkg::refund")
    ]
    assert result["counts"]["unchanged"] == 1


def test_root_testcases_load_like_suite_testcases(tmp_path):
    at_root = load_results(report(tmp_path / "root.xml", OUTCOMES))
    # An unnamed suite adds no owner, so both layouts must load identically.
    in_suite = load_results(report(tmp_path / "suite.xml", f"<testsuite>{OUTCOMES}</testsuite>"))

    assert set(at_root["cases"]) == {"pkg::ok", "fails", "errors", "skips"}
    assert {case: checks["passed"][0]["passed"] for case, checks in at_root["cases"].items()} == {
        "pkg::ok": True,
        "fails": False,
        "errors": None,
        "skips": None,
    }
    for field in ("cases", "usage", "identity"):
        assert at_root[field] == in_suite[field]


def test_removed_root_level_check_is_reported(tmp_path):
    baseline = report(tmp_path / "baseline.xml", OUTCOMES)
    current = report(tmp_path / "current.xml", OUTCOMES.split("<testcase name=")[0])

    result = diff(load_results(baseline), load_results(current))

    assert sorted((row["kind"], row["case_id"]) for row in result["changes"]) == [
        ("removed", "errors"),
        ("removed", "fails"),
        ("removed", "skips"),
    ]
    assert not result["gate_passed"]


def test_root_name_is_unused_and_each_testcase_is_read_once(tmp_path):
    body = (
        '<testcase name="shared"/>'
        '<testsuite name="outer"><testsuite name="inner">'
        '<testcase name="nested"/><testcase classname="pkg" name="twice"/>'
        "</testsuite></testsuite>"
        '<testcase classname="pkg" name="twice"/>'
        '<properties><testcase name="ignored"/></properties>'
    )

    run = load_results(report(tmp_path / "mixed.xml", body))

    assert {case: len(checks["passed"]) for case, checks in run["cases"].items()} == {
        "shared": 1,
        "inner::nested": 1,
        "pkg::twice": 2,
    }
    assert run["identity"]["suites"] == ["inner", "outer"]


def test_unnamed_root_testcase_exits_2_without_output(tmp_path, capsys):
    baseline = report(tmp_path / "baseline.xml", STABLE)
    current = report(
        tmp_path / "current.xml", STABLE + '<testcase name="ok"/><testcase name="  "/>'
    )
    output = tmp_path / "review"

    assert main(["diff", str(baseline), str(current), "--output", str(output)]) == 2

    assert "position 1 in the <testsuites> root has no name" in capsys.readouterr().err
    assert not output.exists()
