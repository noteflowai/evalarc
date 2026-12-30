"""JUnit <error> in both runs; the XML shape is what pytest 8.4 writes."""

import pytest

from evalarc.results_diff import diff, load_results

SETUP_ERROR = (
    '<testcase classname="test_s" name="test_q">'
    "<error message='failed on setup with \"RuntimeError: db down\"'>trace</error></testcase>"
)
COLLECTION_ERROR = (
    '<testcase classname="" name="test_c"><error message="collection failure">x</error></testcase>'
)
SKIP = (
    '<testcase classname="test_s" name="test_q">'
    '<skipped type="pytest.xfail" message="known"/></testcase>'
)
PASS = '<testcase classname="test_s" name="test_q"/>'


def _diff(tmp_path, before, after):
    runs = []
    for name, body in (("base.xml", before), ("cur.xml", after)):
        path = tmp_path / name
        path.write_text(
            f'<testsuites name="pytest tests"><testsuite name="pytest">{body}'
            '<testcase classname="test_s" name="test_ok"/></testsuite></testsuites>'
        )
        runs.append(load_results(path))
    return diff(*runs)


@pytest.mark.parametrize("case", [SETUP_ERROR, COLLECTION_ERROR])
def test_error_in_both_runs_blocks(tmp_path, case):
    result = _diff(tmp_path, case, case)
    assert not result["gate_passed"]
    assert [row["kind"] for row in result["changes"]] == ["unassessed"]


def test_skip_to_error_blocks(tmp_path):
    assert not _diff(tmp_path, SKIP, SETUP_ERROR)["gate_passed"]


@pytest.mark.parametrize(
    "before, after",
    [
        (SKIP, SKIP),
        (SETUP_ERROR, SKIP),
        # An assessed attempt of the same case means something was measured.
        (SETUP_ERROR + PASS, SETUP_ERROR + PASS),
    ],
)
def test_skips_and_measured_cases_do_not_block(tmp_path, before, after):
    assert _diff(tmp_path, before, after)["gate_passed"]
